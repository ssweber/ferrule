"""Rows that end at one screw each have a wire of their own, and the build moves none.

Two contactors of the panel can feed one motor in the field, with no overload after them. Each
row has its own wires to the motor, as it is written, and an `ends-meet` warning says so.
test_ends_meet.py tests the same warning on rows of one line that end at one load or input.
test_chain.py tests the wires of a `chain()`.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import pytest
from test_build import build_all
from test_label_room import COMPOSED
from test_resolve import reverse, shuffle

import ferrule
from ferrule.built import BuiltProject
from ferrule.connect import collect
from ferrule.groups import UnionFind
from ferrule.iolist import io_list
from ferrule.project import RecordedProject

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import C0_10DD2E_D
from ferrule.hardware.generic import *
from ferrule.parts import Load
class SixLead(Device):
    starts = Load("U1", "V1", "W1", symbol="motor_3ph")
    ends = Load("W2", "U2", "V2", symbol="motor_3ph")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
G1, G2, G3 = Rail.supply("G1", "G2", "G3", volts="480vac")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
PE = Rail.earth("PE")
PANEL, FIELD, OTHER = Location("Panel"), Location("Field"), Location("Other panel")
"""
RAILS = {"L1", "L2", "L3", "G1", "G2", "G3", "P", "N", "PE"}

Wires = set[tuple[str, str]]


def drawing(panel: str, field: str, rows: str) -> str:
    """Return a drawing file with the devices *panel* and *field* in their locations."""

    def block(head: str, body: str) -> str:
        return head + "".join(f"    {line}\n" for line in body.splitlines())

    parts = (block("with PANEL:\n", panel), block("with FIELD:\n", field))
    return HEAD + "".join(parts) + block('with Sheet("S"):\n', rows)


def contactors(*tags: str) -> str:
    return "\n".join(f'{tag} = Contactor("{tag}").spare("coil")' for tag in tags)


def relays(*tags: str) -> str:
    """Return relays whose contacts the rows use."""
    return "\n".join(f'{tag} = ControlRelay("{tag}").spare("coil")' for tag in tags)


def overloads(*tags: str) -> str:
    return "\n".join(f'{tag} = Overload("{tag}").spare("95", "96", "97", "98")' for tag in tags)


MOTOR = 'M1 = Motor("M1").pin(Earth, PE)'
LAMP = 'PL1 = PilotLight("PL1").pin(Return, N)'
BANKS = 'TB = Strip("TB", U=Bank(2), V=Bank(2), W=Bank(2))'
BOX = 'TB9 = Strip("TB9", T=Terminals(6, wires=3))'
FORWARD = "with power(L1, L2, L3), wire(F): load(M1)\n"
REVERSE = "with power(L3, L2, L1), wire(R): load(M1)\n"
THIRD = "with power(L1, L2, L3), wire(S): load(M1)\n"
PAIR = FORWARD + REVERSE
ON_K1 = "with power(P), wire(K1): load(PL1)\n"
ON_K2 = "with power(P), wire(K2): load(PL1)\n"
OUT = ("2T1", "4T2", "6T3")
LINE = ("1L1", "3L2", "5L3")
LEADS = ("T1", "T2", "T3")


def links(a: str, out: tuple[str, ...], b: str, into: tuple[str, ...]) -> Wires:
    """Return the three wires from the pins *out* of *a* to the pins *into* of *b*."""
    return {(f"{a}:{x}", f"{b}:{y}") for x, y in zip(out, into, strict=True)}


def to_motor(*tags: str) -> Wires:
    """Return the three wires to M1 from each contactor or overload of *tags*."""
    return {wire for tag in tags for wire in links(tag, OUT, "M1", LEADS)}


# Each drawing with rows that meet, its wires that have no rail at either end, and what its
# `ends-meet` warnings say.
MEET: dict[str, tuple[str, Wires, list[str]]] = {
    "two contactors": (
        drawing(contactors("F", "R"), MOTOR, PAIR),
        to_motor("F", "R"),
        ["F and R each have a wire of their own to M1:T1."],
    ),
    "three contactors": (
        drawing(contactors("F", "R", "S"), MOTOR, PAIR + THIRD),
        to_motor("F", "R", "S"),
        ["F, R and S each have a wire of their own to M1:T1."],
    ),
    "two contactors with an overload each": (
        drawing(
            contactors("F", "R") + "\n" + overloads("O1", "O2"),
            MOTOR,
            PAIR.replace("(F)", "(F, O1)").replace("(R)", "(R, O2)"),
        ),
        links("F", OUT, "O1", LINE) | links("R", OUT, "O2", LINE) | to_motor("O1", "O2"),
        ["O1 and O2 each have a wire of their own to M1:T1."],
    ),
    # Only the first row of each chain runs from the contactor.
    "two contactors with a chain each": (
        drawing(
            contactors("F", "R"),
            MOTOR + '\nwith FIELD: M2 = Motor("M2").pin(Earth, PE)',
            (FORWARD + REVERSE).replace(": load(M1)", ", chain():\n    load(M1)\n    load(M2)"),
        ),
        to_motor("F", "R") | links("M1", LEADS, "M2", LEADS),
        ["F and R each have a wire of their own to M1:T1."],
    ),
    "a soft starter and its bypass contactor": (
        drawing(
            contactors("F")
            + '\nS = SoftStarter("S").pin(Return, N).spare("ST", "Run").pin({"A1": P})',
            MOTOR,
            FORWARD + THIRD,
        ),
        to_motor("F", "S"),
        ["F and S each have a wire of their own to M1:T1."],
    ),
    "a contactor on each of two supplies": (
        drawing(contactors("F", "S"), MOTOR, FORWARD + THIRD.replace("L1, L2, L3", "G1, G2, G3")),
        to_motor("F", "S"),
        ["F and S each have a wire of their own to M1:T1."],
    ),
    "a contactor that feeds two motors": (
        drawing(
            contactors("F", "R", "S"),
            MOTOR + "\n" + MOTOR.replace("M1", "M3"),
            FORWARD
            + "with power(L1, L2, L3), wire(R):\n    load(M1)\n    load(M3)\n"
            + THIRD.replace("M1", "M3"),
        ),
        to_motor("F", "R") | links("R", OUT, "M3", LEADS) | links("S", OUT, "M3", LEADS),
        [
            "F and R each have a wire of their own to M1:T1.",
            "R and S each have a wire of their own to M3:T1.",
        ],
    ),
    # Motors often have a disconnect beside them on the machine.
    "two contactors and a disconnect in the field": (
        drawing(
            contactors("F", "R"),
            MOTOR + '\nDS = Disconnect("DS")',
            PAIR.replace("load(M1)", "feed(DS.poles)") + "with power(DS.poles): load(M1)",
        ),
        links("F", OUT, "DS", ("1", "3", "5"))
        | links("R", OUT, "DS", ("1", "3", "5"))
        | links("DS", ("2", "4", "6"), "M1", LEADS),
        ["F and R each have a wire of their own to DS:1."],
    ),
    "two contactors at the same end of a star-delta motor": (
        drawing(
            contactors("KD", "KS"),
            'M2 = SixLead("M2").spare("starts")',
            "with power(L1, L2, L3), wire(KD): load(M2.ends)\n"
            "with power(G1, G2, G3), wire(KS): load(M2.ends)",
        ),
        links("KD", OUT, "M2", ("W2", "U2", "V2")) | links("KS", OUT, "M2", ("W2", "U2", "V2")),
        ["KD and KS each have a wire of their own to M2:W2."],
    ),
    "two contacts and a lamp": (
        drawing(relays("K1", "K2"), LAMP, ON_K1 + ON_K2),
        {("K1:14", "PL1:X1"), ("K2:14", "PL1:X1")},
        [
            "More than one row ends at PL1. The sheets draw the end of each row, so one device "
            "looks like several."
        ],
    ),
}

ON_BANKS = drawing(
    contactors("F", "R") + "\n" + overloads("O1", "O2") + "\n" + BANKS,
    MOTOR,
    "with power(L1, L2, L3), wire(F, O1, (TB.U, TB.V, TB.W)): load(M1)\n"
    "with power(L3, L2, L1), wire(R, O2): feed((TB.U, TB.V, TB.W))",
)
JUMPED = drawing(
    contactors("F", "R"),
    MOTOR,
    FORWARD
    + "with power(L3, L2, L1): feed(R.poles)\n"
    + 'R.pin({"2T1": F["2T1"], "4T2": F["4T2"], "6T3": F["6T3"]})',
)

# Drawings that say where the wires meet, and drawings with a wire from each place on purpose.
QUIET: dict[str, str] = {
    "one overload after both": drawing(
        contactors("F", "R") + "\n" + overloads("O1"),
        MOTOR,
        PAIR.replace("load(M1)", "feed(O1.poles)") + "with power(O1.poles): load(M1)",
    ),
    "shared terminals after an overload each": ON_BANKS,
    "terminals in the field": drawing(
        contactors("F", "R"),
        MOTOR + "\n" + BOX,
        PAIR.replace("load(M1)", "feed(TB9[1, 2, 3])") + "with power(TB9[1, 2, 3]): load(M1)",
    ),
    "banks in the field": drawing(
        contactors("F", "R"),
        MOTOR + "\n" + BANKS,
        PAIR.replace("load(M1)", "feed((TB.U, TB.V, TB.W))")
        + "with power((TB.U, TB.V, TB.W)): load(M1)",
    ),
    # The drawing names the terminal that each wire to the motor starts at.
    "terminals of its own after each contactor": drawing(
        contactors("F", "R") + "\n" + BOX,
        MOTOR,
        PAIR.replace("(F)", "(F, TB9[1, 2, 3])").replace("(R)", "(R, TB9[4, 5, 6])"),
    ),
    "jumpers that the drawing writes": JUMPED,
    "an Or of two contacts": drawing(
        relays("K1", "K2"), LAMP, "with power(P), wire(Or(K1, K2)): load(PL1)"
    ),
    "an Or of two contactors": drawing(
        contactors("F", "S"), MOTOR, FORWARD.replace("wire(F)", "wire(Or(F, S))")
    ),
    # A wire has to come from each of the two places.
    "contactors in two locations": drawing(
        contactors("F"), MOTOR + '\nwith OTHER: R = Contactor("R").spare("coil")', PAIR
    ),
    "all in one location": drawing(contactors("F", "R") + "\n" + MOTOR, "pass", PAIR),
    # Each switch on the machine has a cable of its own to the panel.
    "two disconnects on the machine": drawing(
        'PWS1 = PowerSupply("PWS1", phases=3).spare("+", "-").pin(Earth, PE)',
        'F = Disconnect("F")\nR = Disconnect("R")',
        (FORWARD + THIRD.replace("S", "R")).replace("M1", "PWS1"),
    ),
    # The star contactor is on the wires of the delta contactor, in the panel.
    "a star-delta starter": drawing(
        contactors("KM", "KD", "KS"),
        'M2 = SixLead("M2")',
        "with power(L1, L2, L3):\n"
        "    with wire(KM): load(M2.starts)\n"
        "    with wire(KD) as (W, U, V): load(M2.ends)\n"
        "with power(W, U, V): feed(KS.poles)\n"
        'KS.pin("2T1", KS["4T2"]).pin("4T2", KS["6T3"])',
    ),
    "a screw that a row names": drawing(
        contactors("F", "R"),
        MOTOR,
        FORWARD
        + "with power(L3, L2, L1): feed(R.poles)\n"
        + 'with power(R["2T1"], R["4T2"], R["6T3"]): load(M1)',
    ),
}


def on_screws(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the start and the end of each wire that has no rail at either end, sorted."""
    ends = [(str(w.start), str(w.end)) for w in built.wires if w.kind != "bar"]
    return sorted(each for each in ends if not RAILS & set(each))


def warned(built: BuiltProject) -> list[str]:
    """Return what the `ends-meet` warnings of *built* say."""
    return [f.problem for f in built.findings if f.code == "ends-meet"]


def built_of(tmp_path: Path, text: str) -> BuiltProject:
    return build_all(tmp_path, text)[1]


@pytest.mark.parametrize("name", MEET)
def test_each_row_has_its_own_wires_and_a_warning_says_so(tmp_path: Path, name: str) -> None:
    text, wires, said = MEET[name]
    path, built = build_all(tmp_path, text)
    assert on_screws(built) == sorted(wires)
    assert warned(built) == said
    assert [f for f in built.findings if f.level == "error"] == []
    for order in (reverse, lambda project: shuffle(project, 1)):
        other = ferrule.build(order(ferrule.record(path)))
        assert on_screws(other) == sorted(wires)
        assert sorted(warned(other)) == sorted(said)


@pytest.mark.parametrize("name", QUIET)
def test_a_drawing_that_says_where_the_wires_go_gets_no_warning(tmp_path: Path, name: str) -> None:
    built = built_of(tmp_path, QUIET[name])
    assert [f for f in built.findings if f.level == "error"] == []
    assert warned(built) == []


def test_the_overloads_land_on_jumpered_pairs_of_terminals(tmp_path: Path) -> None:
    """Each pair of terminals has the wires of both overloads, and one wire goes to the motor."""
    wires = on_screws(built_of(tmp_path, ON_BANKS))
    assert sorted(end for _, end in wires if end.startswith("M1")) == ["M1:T1", "M1:T2", "M1:T3"]
    assert all(start.startswith("TB:") for start, end in wires if end.startswith("M1"))
    landed = {a: b for a, b in wires if a.startswith("O")}
    assert {*landed} == {f"O{n}:{pin}" for n in (1, 2) for pin in OUT}
    assert len({*landed.values()}) == 6


def test_the_warning_points_at_the_second_row(tmp_path: Path) -> None:
    text = MEET["two contactors"][0]
    (found,) = (f for f in built_of(tmp_path, text).findings if f.code == "ends-meet")
    assert found.level == "warning"
    lines = text.splitlines()
    rows = [lines[frame.where.line - 1].strip() for frame in found.frames]
    assert rows == [REVERSE.strip(), FORWARD.strip()]
    assert found.hint == (
        "end these rows with feed() on one overload or on the same banks of terminals, and start "
        "one row to M1 there"
    )


def test_a_jumper_for_each_phase_leaves_one_set_of_wires_to_the_motor(tmp_path: Path) -> None:
    jumped = on_screws(built_of(tmp_path, JUMPED))
    assert jumped == sorted(to_motor("F") | links("F", OUT, "R", OUT))


# Two locks of the reversing pair from a build that joined F and R with jumpers.
NEW_LOCK = """\
version = 2
highest_used = "3"

[wires]
"F:2T1 > M1:T1" = "1"
"R:2T1 > F:2T1" = "1"
"F:4T2 > M1:T2" = "2"
"R:4T2 > F:4T2" = "2"
"F:6T3 > M1:T3" = "3"
"R:6T3 > F:6T3" = "3"
"""
OLD_LOCK = """\
[numbers]
"1" = ["F:2T1", "R:2T1", "M1:T1"]
"2" = ["F:4T2", "R:4T2", "M1:T2"]
"3" = ["F:6T3", "R:6T3", "M1:T3"]

[chains]
"M1:T1" = ["F:2T1", "R:2T1"]
"M1:T2" = ["F:4T2", "R:4T2"]
"M1:T3" = ["F:6T3", "R:6T3"]
"""


@pytest.mark.parametrize(
    ("lock", "jumper"),
    [(NEW_LOCK, "R:{0} > F:{0}"), (OLD_LOCK, "F:{0} > R:{0}")],
    ids=["version 2", "ferrule 0.1"],
)
def test_a_lock_with_jumpers_that_no_row_writes_lists_each_wire_to_move(
    tmp_path: Path, lock: str, jumper: str
) -> None:
    (tmp_path / "panel.ferrule.lock").write_text(lock, encoding="utf-8")
    built = built_of(tmp_path, MEET["two contactors"][0])
    said = [f.message for f in built.findings if f.code == "lock-changed"]
    for n, (pin, lead) in enumerate(zip(OUT, LEADS, strict=True), start=1):
        change = f"wire {n}. Take out {jumper.format(pin)}. Put in R:{pin} > M1:{lead}."
        assert any(change in text for text in said), (change, said)
    numbers = {str(w.end): w.number for w in built.wires}
    assert [numbers[f"M1:{lead}"] for lead in LEADS] == ["1", "2", "3"]


def test_the_io_list_names_each_contact_that_feeds_a_channel(tmp_path: Path) -> None:
    plc = (
        'PLC1 = C0_10DD2E_D("PLC1").pin({("C1", "C2", "C0", "0V"): N, ("V1", "V2"): P, Earth: PE})'
    )
    rows = "".join(f"with power(P), wire(K{n}): sense(PLC1.x[1])\n" for n in (1, 2))
    built = built_of(tmp_path, drawing(plc, relays("K1", "K2"), rows))
    row = next(row for row in io_list(built) if row[1] == "x[1]")
    assert row[6] == "K1, K2"


def moved(project: RecordedProject) -> list[str]:
    """Return each wire of *project* that the drawing does not ask for between its two ends.

    Pins that a mount or a part joins are one place here. So are the terminals of a bank,
    because the build picks among those. Two kinds of wire may join any two places of their
    group: the rows of one `chain()`, and the branches of one `Or`.
    """
    col = collect(project)
    at = {node.text: node.index for node in col.nodes}
    ties = ("mount", "bar", "join")
    place = UnionFind({}, [c for c in col.connections if c.kind in (*ties, "supply")])
    asked = [c for c in col.connections if c.kind not in ties]
    asked += [c for ret in col.rets for c in (ret.connection, ret.supply) if c is not None]
    pairs: set[frozenset[int]] = set()
    grouped: dict[object, set[int]] = defaultdict(set)
    for c in asked:
        pair = frozenset((place.find(c.a), place.find(c.b)))
        pairs.add(pair)
        if c.chain is not None:
            grouped["chain", *c.chain[:2]] |= pair
        if c.kind == "or":
            grouped["or", c.row_or] |= pair
    found = []
    for wire in ferrule.build(project).wires:
        if wire.kind != "bar":
            pair = frozenset(place.find(at[str(end)]) for end in (wire.start, wire.end))
            if pair not in pairs and not any(pair <= group for group in grouped.values()):
                found.append(f"{wire.start} > {wire.end}")
    return found


@pytest.mark.parametrize(
    "text", [*COMPOSED, *(pytest.param(case[0], id=name) for name, case in MEET.items())]
)
def test_each_wire_joins_two_places_that_the_drawing_joins(tmp_path: Path, text: str) -> None:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    assert moved(ferrule.record(path)) == []
