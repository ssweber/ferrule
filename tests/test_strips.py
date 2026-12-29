"""Terminal strips: banks and terminals that rows land on and start from.

Each case builds a short drawing file. test_resolve.py builds the same texts
with their rows and declarations in other orders.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from refused import refused
from test_build import build_all, build_text, caret_text, codes, found, steady
from test_ret import LS1, R1, R2, TS1, ends, panel
from texts import printed, without_ratings

import ferrule
from ferrule.built import BuiltProject

LS2 = LS1.replace("LS1", "LS2")
FU1 = 'FU1 = Fuse("FU1")'
FU2 = FU1.replace("FU1", "FU2")
R1N = R1.replace(".spare", ".pin(Return, N1).spare")
R2N = R1N.replace("R1", "R2")
TB = 'TB = Strip("TB", T=Terminals(4))'
BANKS = 'TB = Strip("TB", P=Bank(6), N=Bank(4), T=Terminals(3))'
COMB = 'TB = Strip("TB", A=Bank(2), J=Comb(), B=Bank(3))'


def build_any(tmp_path: Path, text: str) -> tuple[Path, BuiltProject]:
    """Return the path and the build of *text*, whatever findings recording makes."""
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return path, ferrule.build(ferrule.record(path))


def wires(built: BuiltProject) -> set[tuple[str, str, str | None]]:
    """Return the ends and number of each wire of the wire list, and not the bars of a bank."""
    return {(str(w.start), str(w.end), w.number) for w in built.wires if w.kind != "bar"}


# The wires on a bank have the name of the supply output that feeds it.
SUPPLY = panel(
    'X1, X2 = Rail.supply("X1", "X2", volts="480vac"); '
    f'T1 = Transformer("T1", primary="480vac", secondary="115vac")\n{BANKS}\n{LS1}\n{LS2}\n'
    f"{R1.replace('.spare', '.pin(Return, TB.N).spare')}\n{R2}\nHOT = TB.P",
    "with power(X1, X2): load(T1)\n"
    'with power(T1.x1("hot")): feed(HOT)\n'
    'with power(T1.x2("neutral")): feed(TB.N)\n'
    "with power(HOT, ret=TB.N):\n"
    '    with wire(LS1.no("1"), TB[11]): load(R1)\n'
    "    with wire(TB[12], LS2.no): feed(TB[13])\n"
    "with power(TB[13], ret=TB.N): load(R2)",
)
# A row that passes through a terminal, and the same wires as two rows.
THROUGH = panel(f"{TB}\n{LS1}\n{R1N}", "with power(P):\n    with wire(LS1.no, TB[2]): load(R1)")
TWO_ROWS = panel(
    f"{TB}\n{LS1}\n{R1N}",
    "with power(P):\n    with wire(LS1.no): feed(TB[2])\nwith power(TB[2]): load(R1)",
)
# A row from one terminal to another, written before the row that feeds the first.
CHAIN = panel(
    f"{TB}\n{LS1}\n{R1N}",
    "with power(TB[1]): feed(TB[2])\nwith power(TB[2]): load(R1)\n"
    "with power(P):\n    with wire(LS1.no): feed(TB[1])",
)
COMBED = panel(f"{COMB}\n{R1N}", "with power(P): feed(TB.A)\nwith power(TB.B): load(R1)")
JOINED_BY_WIRE = panel(
    f"{COMB.replace('J=Comb(), ', '')}\n{R1N}",
    "with power(P): feed(TB.A)\nwith power(TB.A): feed(TB.B)\nwith power(TB.B): load(R1)",
)
# Two rows bring one circuit to one bank, and one of them comes through a terminal.
ONE_CIRCUIT = panel(
    f"{COMB}\n{TB.replace('TB', 'TA')}\n{R1N}",
    "with power(P):\n    feed(TB.A)\n    with wire(TA[1]): feed(TB.B)\nwith power(TB.A): load(R1)",
)
# Two switches land on terminals of their own and meet at the coil.
AT_THE_COIL = panel(
    f"{TB}\n{LS1}\n{LS2}\n{R1N}",
    "with power(P):\n    with wire(LS1.no, TB[1]): load(R1)\n    with wire(LS2.no, TB[2]): load(R1)",
)
# An Or joins two points that are both on terminals.
OR_POINTS = panel(
    f"{TB}\n{LS1}\n{LS2}\n{TS1}\nTS2 = TempSwitch('TS2')\n{R1N}",
    "with power(P):\n    with wire(LS1.no, TB[1]) as A: ...\n    with wire(LS2.no, TB[2]) as B: ...\n"
    "with power(A):\n    with wire(TS1.nc, TB[3]) as C: ...\n"
    "with power(C):\n    with wire(Or(And(B, TS2.nc), C)): load(R1)",
)
# A row goes through TB[1] and LS1 to an Or, and then to M1's coil. The branches use a start
# switch and M1's own contact, which are wired through terminals.
START = LS1.replace("LS1", "START")
M1 = R1.replace("R1", "M1").replace('.spare("contact")', ".pin(Return, N1)")
LS3 = LS1.replace("LS1", "LS3")


def or_row(*branches: str, items: str = "T=Terminals(6)", after: str = "", more: str = "") -> str:
    """Return a drawing with *branches* in an Or, *more* devices and the rows *after* it."""
    strip = f'TB = Strip("TB", {items}, B=Bank(4))'
    return panel(
        "\n".join([strip, LS1, M1, START, more]).rstrip(),
        f"with power(P):\n    with wire(TB[1], LS1.no, Or({', '.join(branches)})) as X: load(M1)\n"
        f"{after}",
    )


START_4, SEAL_3 = 'And(START.no("4"), TB[4])', "And(TB[3], M1.contact)"
START_END, SEAL_END = "And(START.no, TB[4])", "And(M1.contact, TB[2])"
THREE_WIRES = "T=Terminals(6, wires=3)"
OR_GOOD = {
    "seal-in": or_row(START_4, SEAL_3),
    "seal-in, other order": or_row(SEAL_3, START_4),
    "middle": or_row("And(START.no, TB[4], LS2.no)", "M1.contact", more=LS2),
    "bank": or_row("And(START.no, TB.B)", "M1.contact"),
    "nested": or_row("Or(And(START.no, TB[4]), And(LS2.no, TB[2]))", "M1.contact", more=LS2),
    "nested in an And": or_row(
        "M1.contact",
        "And(LS3.no, Or(And(LS2.no, TB[2]), And(START.no, TB[4])))",
        more=f"{LS2}\n{LS3}",
    ),
    "two ends": or_row(START_END, SEAL_END, items=THREE_WIRES),
    "room on one": or_row(
        "And(START.no, TB[2])",
        "And(M1.contact, TB[4])",
        items="T=Terminals(3), T2=Terminals(3, wires=3)",
    ),
    "three ends": or_row(START_END, SEAL_END, "And(LS2.no, TB[3])", items=THREE_WIRES, more=LS2),
    "other row": or_row(
        START_4, SEAL_3, items=THREE_WIRES, more=R1N, after="with power(TB[4]): load(R1)"
    ),
}
# Earth pins land on a bank that the earth rail feeds.
THREE = (
    'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")\nPE = Rail.earth("PE")\n'
    'CB1 = Breaker("CB1", poles=3)\nC1 = Contactor("C1").pin(Return, N1)\n'
    'TB = Strip("TB", T=Terminals(6), G=Bank(2))\nMTR1 = Motor("MTR1").pin(Earth, TB.G)'
)
MOTOR = panel(
    THREE,
    "with power(PE): feed(TB.G)\nwith power(P): load(C1)\n"
    "with power(L1, L2, L3):\n    with wire(CB1) as (A, B, C): ...\n"
    "with power(A): feed(TB[1])\nwith power(B): feed(TB[2])\nwith power(C): feed(TB[3])\n"
    "with power(TB[1], TB[2], TB[3]):\n    with wire(C1) as (U, V, W): ...\n"
    "with power(U): feed(TB[4])\nwith power(V): feed(TB[5])\nwith power(W): feed(TB[6])\n"
    "with power(TB[4], TB[5], TB[6]): load(MTR1)",
)
GOOD = {
    "supply": SUPPLY,
    "through": THROUGH,
    "two rows": TWO_ROWS,
    "chain": CHAIN,
    "comb": COMBED,
    "joined by a wire": JOINED_BY_WIRE,
    "one circuit": ONE_CIRCUIT,
    "at the coil": AT_THE_COIL,
    "motor": MOTOR,
    **{f"or, {name}": text for name, text in OR_GOOD.items()},
}


# An Or brings three wires to M1:14 in these drawings. Two of the wires come
# from terminals, so the build can't chain them.
FULL_SCREWS = {
    "or, nested": ["M1:14"],
    "or, nested in an And": ["M1:14"],
}
# Three branches of an Or leave LS1:14 in these drawings, so the build chains them.
CHAINED = {
    "or, nested": ["LS1:14 is chained to START:13, LS2:13, M1:13."],
    "or, three ends": ["LS1:14 is chained to START:13, M1:13, LS2:13."],
}

# Two rows end at one coil in this drawing, each through a terminal of its own.
ENDS_MEET = {"at the coil"}


@pytest.mark.parametrize("name", GOOD)
def test_builds_without_other_findings(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, GOOD[name], "panel.py")
    full = [f"{screw} has 3 wires, and the screw accepts 2." for screw in FULL_SCREWS.get(name, [])]
    findings = without_ratings(built.findings)
    if name in ENDS_MEET:
        findings.remove(next(f for f in findings if f.code == "ends-meet"))
    assert sorted(f.message for f in findings) == sorted(full + CHAINED.get(name, []))


def test_bank_wires_have_the_name_of_the_supply(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, SUPPLY, "panel.py")
    assert ends(built, "R1:A2") == [("TB:8", "neutral", None, 10)]
    assert {
        ("hot", "TB:1", "hot"),
        ("TB:1", "LS1:13", "hot"),
        ("LS1:14", "TB:11", "1"),
        ("TB:11", "R1:A1", "1"),
        ("TB:2", "TB:12", "hot"),
        ("TB:12", "LS2:13", "hot"),
        ("LS2:14", "TB:13", "2"),
        ("TB:13", "R2:A1", "2"),
        ("TB:7", "R2:A2", "neutral"),
    } <= wires(built)
    hot = next(p for p in built.points if p.name == "hot")
    assert printed(hot.pins) == ("LS1:13", "LS2:13", "T1:X1", "TB:P", "TB:12")


def test_passing_through_builds_the_same_wires_as_feed_and_power(tmp_path: Path) -> None:
    _, one = build_text(tmp_path, THROUGH, "panel.py")
    _, two = build_text(tmp_path, TWO_ROWS, "panel.py")
    assert wires(one) == wires(two)
    assert {("LS1:14", "TB:2", "1"), ("TB:2", "R1:A1", "1")} <= wires(one)


def test_a_comb_makes_no_wire(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, COMBED, "panel.py")
    assert wires(built) == {("P", "TB:1", "P"), ("TB:3", "R1:A1", "P"), ("N1", "R1:A2", "N1")}


def test_the_lock_lists_each_terminal_of_a_wire(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, CHAIN, "panel.py")
    # The first wire of the point runs between two terminals.
    assert ferrule.new_numbers(built) == {"1": ("TB:1", "TB:2", "R1:A1", "LS1:14")}


def test_an_or_of_two_points_on_terminals_is_no_meeting(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, OR_POINTS, "panel.py")
    assert "rows-joined" not in {f.code for f in built.findings}


def test_a_branch_may_be_a_point_on_a_terminal(tmp_path: Path) -> None:
    text = panel(
        f"{TB}\n{LS1.replace('LS1', 'PB')}\n"
        'C1 = Contactor("C1", aux="NO").pin(Return, N1)\n'
        'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")\nPE = Rail.earth("PE")\n'
        'MTR1 = Motor("MTR1").pin(Earth, PE)',
        "with power(P):\n    with wire(PB.no, TB[3]) as B: ...\n"
        "    with wire(Or(C1.aux, B)): load(C1)\n"
        "with power(L1, L2, L3):\n    with wire(C1): load(MTR1)",
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert without_ratings(built.findings) == []
    assert {("PB:14", "TB:3", "1"), ("C1:14", "C1:A1", "1")} <= wires(built)


# ── terminals inside an Or ──────────────────────────────────────────────


def or_wires(built: BuiltProject) -> set[frozenset[str]]:
    """Return the two ends of each wire past LS1, except the wire to M1's return."""
    known = [{"P", "TB:1"}, {"TB:1", "LS1:13"}, {"N1", "M1:A2"}]
    return {
        frozenset((str(w.start), str(w.end)))
        for w in built.wires
        if {str(w.start), str(w.end)} not in known
    }


SEAL_WIRES = "LS1:14 START:13, START:14 TB:4, LS1:14 TB:3, TB:3 M1:13, TB:4 M1:14, M1:14 M1:A1"
# The wires past LS1 of some of the texts in OR_GOOD.
OR_WIRES = {
    "seal-in": SEAL_WIRES,
    "seal-in, other order": SEAL_WIRES,
    # The three branches leave from LS1:14, so the build chains them in branch order.
    "nested": "LS1:14 START:13, START:14 TB:4, START:13 LS2:13, LS2:14 TB:2, LS2:13 M1:13, TB:4 M1:14, "
    "TB:2 M1:14, M1:14 M1:A1",
    "bank": "LS1:14 START:13, START:14 TB:7, LS1:14 M1:13, TB:7 M1:14, M1:14 M1:A1",
    # The row leaves from TB[4], which accepts three wires.
    "room on one": "LS1:14 START:13, START:14 TB:2, LS1:14 M1:13, M1:14 TB:4, TB:2 TB:4, TB:4 M1:A1",
    # Three terminals meet in a chain, so none has more than three wires.
    # The build also chains the three branches that leave from LS1:14.
    "three ends": "LS1:14 START:13, START:14 TB:4, M1:13 LS2:13, LS2:14 TB:3, START:13 M1:13, M1:14 TB:2, "
    "TB:4 TB:3, TB:3 TB:2, TB:2 M1:A1",
}


@pytest.mark.parametrize("name", OR_WIRES)
def test_the_wires_of_terminals_in_an_or(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, OR_GOOD[name], "panel.py")
    assert or_wires(built) == {frozenset(pair.split()) for pair in OR_WIRES[name].split(", ")}


OR_BRANCHES = [
    (START_4, SEAL_3),
    (START_END, SEAL_END),
    ("And(START.no, TB.B)", SEAL_END),
    ("START.no", SEAL_END, "And(LS2.no, TB[4])"),
    ("START.no", "M1.contact", "And(LS2.no, TB[4])"),
]


def unchained(built: BuiltProject) -> list[str]:
    """Return the wires of or_wires, each with the ends that the rows draw.

    A chain starts its wires in the order of the branches.
    The ends that the rows draw must not depend on that order.
    """
    pairs = or_wires(built)
    return sorted(
        " ".join(sorted(map(str, w.drawn or (w.start, w.end))))
        for w in built.wires
        if frozenset((str(w.start), str(w.end))) in pairs
    )


@pytest.mark.parametrize("branches", OR_BRANCHES, ids=" ".join)
def test_the_order_of_the_branches_changes_no_wire(
    tmp_path: Path, branches: tuple[str, ...]
) -> None:
    more = LS2 if len(branches) > 2 else ""
    results = []
    for order in (branches, branches[::-1]):
        _, built = build_text(tmp_path, or_row(*order, more=more), "panel.py")
        results.append((unchained(built), steady(built)))
    assert results[0] == results[1]


def test_two_terminals_that_meet_leave_one_full(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, or_row(START_END, SEAL_END), "panel.py")
    (full,) = built.findings
    assert full.code == "terminal-full"
    assert full.message == "TB:2 has 3 wires, and the terminal accepts 2."


def test_other_rows_count_against_a_terminal_in_an_or(tmp_path: Path) -> None:
    text = or_row(START_4, SEAL_3, more=R1N, after="with power(TB[4]): load(R1)")
    _, built = build_text(tmp_path, text, "panel.py")
    assert [f.code for f in built.findings] == ["terminal-full"]


@pytest.mark.parametrize("branches", [(START_4, SEAL_3), (SEAL_3, START_4)], ids=" ".join)
def test_another_circuit_on_a_terminal_in_an_or(tmp_path: Path, branches: tuple[str, str]) -> None:
    after = "with power(P):\n    with wire(LS2.no): feed(TB[4])"
    _, built = build_text(tmp_path, or_row(*branches, more=LS2, after=after), "panel.py")
    assert "rows-joined" not in {f.code for f in built.errors}
    (meet,) = [f for f in built.findings if f.code == "paths-meet"]
    assert "3 paths from P lead to TB:4" in meet.message
    # From another rail, the row only gets the warning of its contact.
    after = after.replace("power(P)", "power(N2)")
    _, built = build_text(tmp_path, or_row(*branches, more=LS2, after=after), "panel.py")
    assert built.errors == []
    (meet,) = [f for f in built.findings if f.code == "supplies-meet"]
    assert meet.message == "These lines come from N2 and P, and TB:4 can connect them."


# Two starters. Each writes the branches of its Or, and some have a row or two more.
STARTERS = {
    "one terminal": (
        ("And(START1.no, TB[4])", "M1.contact"),
        ("And(START2.no, TB[4])", "M2.contact"),
        "",
    ),
    "one bank": (
        ("And(START1.no, TB.B)", "M1.contact"),
        ("And(START2.no, TB.B)", "M2.contact"),
        "",
    ),
    "seal-in branch": (
        ("START1.no", "And(M1.contact, TB[4])"),
        ("START2.no", "And(M2.contact, TB[4])"),
        "",
    ),
    "terminals that a row joins": (
        ("And(START1.no, TB[4])", "M1.contact"),
        ("And(START2.no, TB[5])", "M2.contact"),
        "with power(TB[4]): feed(TB[5])",
    ),
}


@pytest.mark.parametrize("flip", [False, True], ids=["", "other order"])
@pytest.mark.parametrize("rail", ["N2", "P"])
@pytest.mark.parametrize("name", STARTERS)
def test_two_starters_on_one_terminal(tmp_path: Path, name: str, rail: str, flip: bool) -> None:
    first, second, more = STARTERS[name]
    devices = ['TB = Strip("TB", T=Terminals(12, wires=4), B=Bank(6))']
    for n in (1, 2):
        devices += [M1.replace("M1", f"M{n}")]
        devices += [LS1.replace("LS1", f"{tag}{n}") for tag in ("START", "STOP")]
    rows = ""
    for n, start, branches in ((1, "P", first), (2, rail, second)):
        ors = ", ".join(branches[::-1] if flip else branches)
        rows += f"with power({start}):\n    with wire(STOP{n}.no, Or({ors})): load(M{n})\n"
    text = panel("\n".join(devices), rows + more)
    _, built = build_text(tmp_path, text, "panel.py")
    if rail == "N2":
        assert [f.code for f in built.findings] == ["supplies-meet"]
        return
    # The starters share the rail. The warning names the paths of both, with their stop buttons.
    (meet,) = built.findings
    assert meet.code == "paths-meet"
    assert meet.message.startswith("4 paths from P lead to TB:")
    paths = meet.message.partition(": ")[2].split(" / ")
    assert len(paths) == 4
    for n in (1, 2):
        assert any(p.endswith(f"STOP{n}.no, START{n}.no") for p in paths)
        assert f"STOP{n}.no, M{n}.contact" in paths


# Two branches of one Or end on one terminal or bank. They come from LS1 by two paths.
OR_MEET = {
    "two branches on one terminal": or_row(
        "And(START.no, TB[4])", "And(M1.contact, TB[4])", items=THREE_WIRES
    ),
    "two branches on one bank": or_row("And(START.no, TB.B)", "And(M1.contact, TB.B)"),
}
# A row of its own goes from the end of the Or back to TB[4], where a branch ends.
OR_END = or_row(START_4, SEAL_3, after="with power(X): feed(TB[4])")


@pytest.mark.parametrize("text", OR_MEET.values(), ids=OR_MEET)
def test_two_branches_of_an_or_that_meet_at_a_terminal(tmp_path: Path, text: str) -> None:
    # The Or already says that the branches are one circuit, so there is no warning.
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []


def test_a_row_from_the_end_of_an_or_back_to_a_branch(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, OR_END, "panel.py")
    (meet,) = built.findings
    assert meet.code == "paths-meet"
    assert meet.problem == "2 paths from LS1:14 lead to TB:4: START.no / TB:3, M1.contact"


# The terminal would join both sides of a contact in the row.
OR_JOINED = {
    "two Ors in series": or_row(
        "And(START.no, TB.B)", "M1.contact), Or(And(LS2.no, TB.B)", "LS3.no", more=f"{LS2}\n{LS3}"
    ),
}


@pytest.mark.parametrize("text", OR_JOINED.values(), ids=OR_JOINED)
def test_one_row_that_brings_two_points_to_a_terminal(tmp_path: Path, text: str) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert "rows-joined" in {f.code for f in built.errors}


# Two circuits meet at one terminal or bank, through the Ors of two rows.
SHARED = {
    "terminals only": "with power(P):\n    with wire(LS1.no, Or(TB[4], TB[5])): load(R1)\n"
    "with power(N2):\n    with wire(LS2.no, Or(TB[6], TB[5])): load(R2)",
    "terminals and a bank only": "with power(P):\n    with wire(LS1.no, Or(TB[4], TB.B)): load(R1)\n"
    "with power(N2):\n    with wire(LS2.no, Or(TB[6], TB.B)): load(R2)",
    "branches that start at a point": "with power(P):\n    with wire(LS1.no) as X: ...\n"
    "with power(N2):\n    with wire(LS2.no) as Y: ...\n"
    "with power(P):\n    with wire(Or(And(X, TB[4]), And(X, TB[5]))): load(R1)\n"
    "with power(N2):\n    with wire(Or(And(Y, TB[6]), And(Y, TB[5]))): load(R2)",
    "contacts in one": "with power(P):\n    with wire(LS1.no, Or(TB[4], TB[5])): load(R1)\n"
    "with power(N2):\n    with wire(LS2.no, Or(And(LS3.no, TB[5]), LS4.no)): load(R2)",
    "points on terminals": "with power(P):\n    with wire(LS1.no) as X: ...\n"
    "with power(N2):\n    with wire(LS2.no) as Y: ...\n"
    "with power(X):\n    with wire(TB[5]) as B: ...\nwith power(Y): feed(TB[5])\n"
    "with power(P):\n    with wire(Or(X, B)): load(R1)\n"
    "with power(N2):\n    with wire(Or(Y, B)): load(R2)",
}
SHARED_DEVICES = 'TB = Strip("TB", T=Terminals(12, wires=6), B=Bank(6))\n' + "\n".join(
    [LS1, LS2, LS3, LS1.replace("LS1", "LS4"), R1N, R2N]
)
SHARED_TEXTS = {
    f"{name}, {rails}": panel(
        SHARED_DEVICES, rows if rails == "two rails" else rows.replace("power(N2)", "power(P)")
    )
    for name, rows in SHARED.items()
    for rails in ("two rails", "one rail")
}


@pytest.mark.parametrize("text", SHARED_TEXTS.values(), ids=SHARED_TEXTS)
def test_the_wires_of_an_or_are_no_proof_of_one_circuit(tmp_path: Path, text: str) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    two_rails = "power(N2)" in text
    code, other = ("supplies-meet", "paths-meet")[:: 1 if two_rails else -1]
    assert not {other, "rows-joined"} & {f.code for f in built.findings}
    met = [f.message for f in built.findings if f.code == code]
    assert met
    if two_rails:
        assert all(m.startswith("These lines come from N2 and P, and TB:") for m in met)
    else:
        assert all("TB:5" in message or "TB:B" in message for message in met)


# The Or joins Y to B, and the one row on TB[4] passes. So the rows on TB[2] are one circuit.
# LS3 starts at another rail, so they are not two paths from one wire.
PASSED_ROWS = (
    "with power(P):\n    with wire(LS1.no) as X: ...\n"
    "with power(X):\n    with wire(TB[4]) as B: ...\n"
    "with power(N2):\n    with wire(FU1, Or(LS3.no, B)) as Y: ...\n"
    "with power(X): feed(TB[2])\nwith power(Y): feed(TB[2])\nwith power(TB[2]): load(R1)"
)
PASSED_DEVICES = f"TB = Strip('TB', T=Terminals(4, wires=3))\n{LS1}\n{FU1}\n{LS3}\n{R1N}"
PASSED = panel(PASSED_DEVICES, PASSED_ROWS)


def test_an_or_wire_counts_once_its_terminal_passes(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, PASSED, "panel.py")
    assert built.errors == []


def test_an_or_wire_never_counts_if_its_terminal_fails(tmp_path: Path) -> None:
    rows = f"{PASSED_ROWS}\nwith power(N2): feed(TB[4])"
    _, built = build_text(tmp_path, panel(PASSED_DEVICES, rows), "panel.py")
    (joined,) = [f.message for f in built.errors if f.code == "rows-joined"]
    assert "TB:4" in joined
    # The rows on TB[2] stand. Y brings N2 there through LS3 alone.
    (met,) = [f.message for f in built.findings if f.code == "supplies-meet"]
    assert met == "These lines come from N2 and P, and TB:2 can connect them."


def test_a_wire_across_a_contact_in_an_or_is_a_bypass(tmp_path: Path) -> None:
    after = "with power(TB[3]): feed(TB[4])"
    _, built = build_text(tmp_path, or_row(START_4, SEAL_3, after=after), "panel.py")
    assert {"rows-joined", "bypassed"} <= {f.code for f in built.errors}


def test_a_strip_without_a_list_is_as_before(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path, panel(f'TB = Strip("TB")\n{R1N}', "with power(P): load(R1)"), "panel.py"
    )
    assert built.findings == []


# ── two circuits ────────────────────────────────────────────────────────

# Two rows bring different circuits to one place. The last item names the terminals of the place.
TWO_CIRCUITS = {
    "one terminal": (
        f"{TB}\n{R1N}",
        "with power(P): feed(TB[1])\nwith power(N2): feed(TB[1])\nwith power(TB[1]): load(R1)",
        "TB:1",
    ),
    "one bank": (
        f"{BANKS}\n{R1N}",
        "with power(P): feed(TB.P)\nwith power(N2): feed(TB.P)\nwith power(TB.P): load(R1)",
        "TB:P",
    ),
    "a comb": (
        f"{COMB}\n{R1N}",
        "with power(P): feed(TB.A)\nwith power(N2): feed(TB.B)\nwith power(TB.B): load(R1)",
        "TB:A and TB:B",
    ),
    "a wire between terminals": (
        f"{TB}\n{R1N}",
        "with power(P): feed(TB[1])\nwith power(N2): feed(TB[2])\n"
        "with power(TB[1]): feed(TB[2])\nwith power(TB[2]): load(R1)",
        "TB:1 and TB:2",
    ),
}
# A wire leads past the one part between a rail and a terminal.
PAST_A_PART = {
    "passing through": panel(
        f"{TB}\n{LS1}\n{R1N}\n{R2N}",
        "with power(P):\n    with wire(LS1.no, TB[1]): load(R1)\n    with wire(TB[1]): load(R2)",
    ),
    "past a fuse": panel(
        f"{TB}\n{FU1}\n{R1N}",
        "with power(P):\n    with wire(FU1): feed(TB[1])\n    feed(TB[1])\n"
        "with power(TB[1]): load(R1)",
    ),
}
TWO_CIRCUIT_TEXTS = {name: panel(*case[:2]) for name, case in TWO_CIRCUITS.items()} | PAST_A_PART


@pytest.mark.parametrize("name", TWO_CIRCUITS)
def test_two_circuits_on_one_place(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, TWO_CIRCUIT_TEXTS[name], "panel.py")
    (joined,) = [f for f in built.findings if f.level == "error"]
    pins = TWO_CIRCUITS[name][2]
    assert joined.code == "rows-joined"
    assert joined.problem == f"These lines come from N2 and P, and {pins} would connect them."
    assert len(joined.frames) == 2
    # The build leaves the rows out, so no point has two rails.
    assert all(len(p.rails) < 2 for p in built.points)


@pytest.mark.parametrize(("name", "tag"), [("passing through", "LS1.no"), ("past a fuse", "FU1")])
def test_a_wire_past_a_part_is_a_bypass_at_a_terminal(tmp_path: Path, name: str, tag: str) -> None:
    _, built = build_text(tmp_path, PAST_A_PART[name], "panel.py")
    (bypassed,) = [f for f in built.errors if f.code == "bypassed"]
    assert bypassed.hint == (
        f"remove the connection that joins the two sides of {tag}, often a second row that lands "
        "on its far side"
    )
    assert "rows-joined" not in {f.code for f in built.errors}


# Two circuits reach CR1's common, and one of them comes through a terminal.
FORM_C = (
    "from dataclasses import dataclass\n"
    "from ferrule.device import Device\n"
    "from ferrule.parts import Contact, Load\n"
) + panel(
    f'{TB}\n{LS1}\n{LS2}\nCR1 = FormC("CR1").pin(Return, N1)\n{R1N}\n{R2N}',
    "with power(P):\n    load(CR1.coil)\n    with wire(LS1.no): feed(TB[1])\n"
    "    with wire({other}): feed(CR1.contact.nc)\n"
    "with power(TB[1]): feed(CR1.contact.no)\n"
    "with power(CR1.contact.no): load(R1)\nwith power(CR1.contact.nc): load(R2)",
).replace(
    "MAIN = ",
    "@dataclass(kw_only=True)\nclass FormC(Device):\n"
    '    coil = Load("A1", Return("A2"), default=True)\n'
    '    contact = Contact(no=("11", "14"), nc=("11", "12"))\nMAIN = ',
    1,
)
OTHER_CIRCUIT = FORM_C.format(other="LS2.no")
SAME_CIRCUIT = FORM_C.replace("wire({other})", "power(TB[1])")


def test_a_terminal_passes_its_circuit_on(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, OTHER_CIRCUIT, "panel.py")
    assert "rows-joined" in {f.code for f in built.findings}
    assert ends(built, "CR1:11") == []
    _, built = build_text(tmp_path, SAME_CIRCUIT, "panel.py")
    assert "rows-joined" not in {f.code for f in built.findings}


def test_contactors_may_meet_at_a_terminal(tmp_path: Path) -> None:
    text = panel(
        THREE.replace("\nCB1", '\nC2 = Contactor("C2").pin(Return, N1)\nCB1'),
        "with power(L1, L2, L3):\n    with wire(C1) as (A, B, C): ...\n"
        "with power(L3, L2, L1):\n    with wire(C2) as (D, E, F): ...\n"
        "for point, n in zip((A, B, C, D, E, F), (1, 2, 3, 1, 2, 3)):\n"
        "    with power(point): feed(TB[n])\n"
        "with power(TB[1], TB[2], TB[3]): load(MTR1)",
    )
    _, built = build_text(tmp_path, text, "panel.py")
    codes = [f.code for f in built.findings]
    assert "rows-joined" not in codes
    assert codes.count("contactors-both-on") == 1


# ── mistakes ────────────────────────────────────────────────────────────

# The devices, the rows, the code, the line of the finding, its caret and part of its hint.
MISTAKES = {
    "not fed": (
        f"{TB}\n{R1N}",
        "with power(TB[3]): load(R1)",
        "not-fed",
        9,
        "TB[3]",
        "feed(TB[3])",
    ),
    "bank not fed": (
        f"{BANKS}\n{R1.replace('.spare', '.pin(Return, TB.N).spare')}",
        "with power(P): load(R1)",
        "not-fed",
        7,
        "TB.N",
        "feed(TB.N)",
    ),
    "ret not fed": (
        f"{BANKS}\n{R1}",
        "with power(P, ret=TB.N): load(R1)",
        "not-fed",
        9,
        "TB.N",
        "feed(TB.N)",
    ),
    "chain not fed": (
        f"{TB}\n{R1N}",
        "with power(TB[2]): load(R1)\nwith power(TB[1]): feed(TB[2])",
        "not-fed",
        10,
        "TB[1]",
        "feed(TB[1])",
    ),
    "ring of terminals": (
        f"{TB}\n{R1N}",
        "with power(TB[1]): feed(TB[2])\nwith power(TB[2]):\n    feed(TB[1])\n    load(R1)",
        "not-fed",
        9,
        "TB[1]",
        "feed(TB[1])",
    ),
    "not started": (
        TB,
        "with power(P): feed(TB[3])",
        "not-started",
        8,
        "TB[3]",
        "power(TB[3])",
    ),
    "full": (
        f"{TB}\n{R1N}\n{R2N}",
        "with power(P):\n    with wire(TB[1]):\n        load(R1)\n        load(R2)",
        "terminal-full",
        11,
        "TB[1]",
        "another terminal",
    ),
    "three lines": (
        f'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")\n{TB}',
        "with power(L1, L2, L3): feed(TB[1])",
        "line-count",
        9,
        "TB[1]",
        "the row has 3 lines, and this is 1 place: TB[1]. Add 2",
    ),
    "bare strip of banks": (
        f'TB = Strip("TB", P=Bank(2))\n{LS1}\n{R1N}',
        "with power(P):\n    with wire(LS1.no, TB): load(R1)",
        "bare-strip",
        11,
        "TB",
        "name a bank: TB.P",
    ),
    "bare strip in a feed": (
        f"{TB}\n{LS1}",
        "with power(P):\n    with wire(LS1.no): feed(TB)",
        "bare-strip",
        10,
        "TB",
        "name a free terminal: TB[1], TB[2], TB[3], TB[4]",
    ),
    "bare strip in a power": (
        f"{BANKS}\n{R1N}",
        "with power(TB): load(R1)",
        "bare-strip",
        9,
        "TB",
        "TB.P, TB.N",
    ),
    "number on a terminal": (
        f"{TB}\n{R1N}",
        'with power(P):\n    with wire(TB[1]("5")): load(R1)',
        "label-point",
        10,
        'TB[1]("5")',
        "PB1",
    ),
    "~ on a terminal": (
        f"{TB}\n{R1N}",
        "with power(P):\n    with wire(~TB[1]): load(R1)",
        "nc-point",
        10,
        "~TB[1]",
        "remove the ~",
    ),
    "load": (TB, "with power(P): load(TB[1])", "wrong-verb", 8, "TB[1]", "feed(TB[1])"),
    "bypass in an Or": (
        f"{TB}\n{LS1}\n{LS2}\n{R1N}",
        "with power(P):\n    with wire(Or(And(LS1.no, LS2.no), And(TB[1], TB[2]))): load(R1)",
        "bypassed",
        12,
        "TB[2]",
        "remove the branch",
    ),
    "bypass by the terminal before the Or": (
        f"{TB}\n{LS1}\n{LS2}\n{R1N}",
        "with power(P):\n    with wire(TB[1], Or(And(LS1.no, LS2.no), TB[1])): load(R1)",
        "bypassed",
        12,
        "TB[1]",
        "remove the branch",
    ),
    "number on a terminal in an Or": (
        f"{TB}\n{LS1}\n{LS2}\n{R1N}",
        "with power(P):\n    with wire(Or(LS1.no, And(LS2.no, TB[1]('5')))): load(R1)",
        "label-point",
        12,
        "TB[1]('5')",
        "PB1",
    ),
    "tag of a device": (
        f'TB = Strip("R1", T=Terminals(1))\n{R1N}',
        "with power(P):\n    with wire(TB[1]): load(R1)",
        "duplicate-tag",
        6,
        '"R1"',
        "tag of its own",
    ),
}
MISTAKE_TEXTS = {name: panel(*case[:2]) for name, case in MISTAKES.items()}


@pytest.mark.parametrize("name", MISTAKES)
def test_mistake(tmp_path: Path, name: str) -> None:
    _, _, code, line, caret, hint = MISTAKES[name]
    path, built = build_any(tmp_path, MISTAKE_TEXTS[name])
    finding = found(built.findings, code, path, line)
    assert hint in finding.hint
    assert caret_text(finding) == caret
    errors = [f.code for f in built.findings if f.level == "error"]
    # Too many wires on a terminal is a warning.
    assert errors == ([] if code in ("not-started", "terminal-full") else [code])


@pytest.mark.parametrize(
    ("items", "hint"),
    [
        ("A=Bank(2), J=Comb()", "between two Bank()"),
        ("J=Comb(), A=Bank(2)", "between two Bank()"),
        ("A=Bank(2), J=Comb(), T=Terminals(2)", "between two Bank()"),
        ("T=Terminals(0)", "T=Terminals(10)"),
        ("4", "write each group as a keyword"),
    ],
)
def test_mistake_in_the_list(tmp_path: Path, items: str, hint: str) -> None:
    text = panel(f'{R1N}\nTX = Strip("TX", {items})', "with power(P): load(R1)")
    path, built = build_any(tmp_path, text)
    assert codes(built) == [("strip-item", 7)]
    assert hint in found(built.findings, "strip-item", path, 7).hint


def test_two_strips_with_one_tag_in_two_locations(tmp_path: Path) -> None:
    text = panel(
        f"{TB}\n{R1N}",
        "with power(P):\n    with wire(TB[1]): load(R1)",
        'with Location("Field"): TX = Strip("TB", T=Terminals(1))\n',
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [("duplicate-tag", 11)]


@pytest.mark.parametrize(
    ("line", "label", "hint"),
    [
        ("TB[14]", "TB has no TB[14]", "TB[11] to TB[13]"),
        ("TB[0]", "TB has no TB[0]", "TB.P, TB.N"),
        ("TB['P']", "TB has no TB['P']", "write TB.P"),
        ("TB.Q", "TB has no TB.Q", "TB.P, TB.N"),
        ("TB['7']", "TB has no TB['7']", "write TB[7]"),
        ('T2 = Strip("T2"); T2[1]', "T2 has no T2[1]", 'Strip("T2", T=Terminals(10))'),
        ('Strip("T2", tag=Bank(2))', "a group can't be called 'tag'", "another name"),
        ('Strip("T2", **{"24V": Bank(2)})', "a group can't be called '24V'", "short Python name"),
    ],
)
def test_unknown_name_is_a_finding(tmp_path: Path, line: str, label: str, hint: str) -> None:
    caught = refused(build_all(tmp_path, panel(f"{BANKS}\n{line}", "pass")))
    assert caught.frames[0].label == label
    assert hint in caught.hint


@pytest.mark.parametrize(("wires", "codes"), [(2, ["terminal-full"]), (3, []), (4, [])])
def test_a_strip_says_how_many_wires_a_terminal_accepts(
    tmp_path: Path, wires: int, codes: list[str]
) -> None:
    declare = f'TB = Strip("TB", T=Terminals(4, wires={wires}))\n{R1N}\n{R2N}'
    row = "with power(P):\n    with wire(TB[1]):\n        load(R1)\n        load(R2)"
    _, built = build_any(tmp_path, panel(declare, row))
    assert [f.code for f in built.findings] == codes


@pytest.mark.parametrize("wires", ["0", "True", "'4'"])
def test_wires_is_a_number(tmp_path: Path, wires: str) -> None:
    text = f'TB = Strip("TB", T=Terminals(4, wires={wires}), T2=Terminals(2))\n{R1N}'
    row = "with power(P):\n    with wire(TB[1], TB[5]): load(R1)"
    _, built = build_any(tmp_path, panel(text, row))
    assert [f.code for f in built.findings] == ["strip-item"]
