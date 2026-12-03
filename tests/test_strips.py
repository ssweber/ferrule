"""Terminal strips: banks and terminals that rows land on and start from.

Each case builds a short drawing file. test_resolve.py builds the same texts
with their rows and declarations in other orders.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_text, caret_text, codes, found
from test_ret import LS1, R1, R2, TS1, ends, panel

import ferrule
from ferrule.built import BuiltProject
from ferrule.findings import RecordError

LS2 = LS1.replace("LS1", "LS2")
FU1 = 'FU1 = Fuse("FU1")'
FU2 = FU1.replace("FU1", "FU2")
R1N = R1.replace(".unused", ".pin(Return, N1).unused")
R2N = R1N.replace("R1", "R2")
TB = 'TB = Strip("TB", [Terminals(4)])'
BANKS = 'TB = Strip("TB", [Bank("P", 6), Bank("N", 4), Terminals(3)])'
COMB = 'TB = Strip("TB", [Bank("A", 2), Comb(), Bank("B", 3)])'


def build_any(tmp_path: Path, text: str) -> tuple[Path, BuiltProject]:
    """Return the path and the build of *text*, whatever findings recording makes."""
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return path, ferrule.build(ferrule.record(path))


def wires(built: BuiltProject) -> set[tuple[str, str, str | None]]:
    return {(w.start, w.end, w.number) for w in built.wires}


# The wires on a bank have the name of the supply output that feeds it.
SUPPLY = panel(
    f'T1 = Transformer("T1", primary=480, secondary=115)\n{BANKS}\n{LS1}\n{LS2}\n'
    f"{R1.replace('.unused', '.pin(Return, TB.N).unused')}\n{R2}\nHOT = TB.P",
    "with power(P, N1): load(T1)\n"
    'with power(T1.x1("hot")): feed(HOT)\n'
    'with power(T1.x2("neutral")): feed(TB.N)\n'
    "with power(HOT, ret=TB.N):\n"
    '    with wire(LS1("1"), TB[11]): load(R1)\n'
    "    with wire(TB[12], LS2): feed(TB[13])\n"
    "with power(TB[13], ret=TB.N): load(R2)",
)
# A row that passes through a terminal, and the same wires as two rows.
THROUGH = panel(f"{TB}\n{LS1}\n{R1N}", "with power(P):\n    with wire(LS1, TB[2]): load(R1)")
TWO_ROWS = panel(
    f"{TB}\n{LS1}\n{R1N}",
    "with power(P):\n    with wire(LS1): feed(TB[2])\nwith power(TB[2]): load(R1)",
)
# A row from one terminal to another, written before the row that feeds the first.
CHAIN = panel(
    f"{TB}\n{LS1}\n{R1N}",
    "with power(TB[1]): feed(TB[2])\nwith power(TB[2]): load(R1)\n"
    "with power(P):\n    with wire(LS1): feed(TB[1])",
)
COMBED = panel(f"{COMB}\n{R1N}", "with power(P): feed(TB.A)\nwith power(TB.B): load(R1)")
JOINED_BY_WIRE = panel(
    f"{COMB.replace('Comb(), ', '')}\n{R1N}",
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
    "with power(P):\n    with wire(LS1, TB[1]): load(R1)\n    with wire(LS2, TB[2]): load(R1)",
)
# An Or joins two points that are both on terminals.
OR_POINTS = panel(
    f"{TB}\n{LS1}\n{LS2}\n{TS1}\nTS2 = TempSwitch('TS2')\n{R1N}",
    "with power(P):\n    with wire(LS1, TB[1]) as A: ...\n    with wire(LS2, TB[2]) as B: ...\n"
    "with power(A):\n    with wire(~TS1, TB[3]) as C: ...\n"
    "with power(C):\n    with wire(Or(And(B, ~TS2), C)): load(R1)",
)
# Earth pins land on a bank that the earth rail feeds.
THREE = (
    'L1, L2, L3, PE = Rail("L1"), Rail("L2"), Rail("L3"), Rail("PE", earth=True)\n'
    'CB1 = Breaker("CB1", poles=3)\nC1 = Contactor("C1").pin(Return, N1)\n'
    'TB = Strip("TB", [Terminals(6), Bank("G", 2)])\nMTR1 = Motor("MTR1").pin(Earth, TB.G)'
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
}


@pytest.mark.parametrize("text", GOOD.values(), ids=GOOD)
def test_builds_without_findings(tmp_path: Path, text: str) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []


def test_bank_wires_have_the_name_of_the_supply(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, SUPPLY, "panel.py")
    assert ends(built, "R1:A2") == [("TB:8", "neutral", None, 10)]
    assert {
        ("hot", "TB:1", "hot"),
        ("TB:1", "LS1:1", "hot"),
        ("LS1:2", "TB:11", "1"),
        ("TB:11", "R1:A1", "1"),
        ("TB:2", "TB:12", "hot"),
        ("TB:12", "LS2:1", "hot"),
        ("LS2:2", "TB:13", "2"),
        ("TB:13", "R2:A1", "2"),
        ("TB:7", "R2:A2", "neutral"),
    } <= wires(built)
    hot = next(p for p in built.points if p.name == "hot")
    assert hot.pins == ("T1:X1-1", "LS1:1", "LS2:1", "TB:P", "TB:12")


def test_passing_through_builds_the_same_wires_as_feed_and_power(tmp_path: Path) -> None:
    _, one = build_text(tmp_path, THROUGH, "panel.py")
    _, two = build_text(tmp_path, TWO_ROWS, "panel.py")
    assert wires(one) == wires(two)
    assert {("LS1:2", "TB:2", "1"), ("TB:2", "R1:A1", "1")} <= wires(one)


def test_a_comb_makes_no_wire(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, COMBED, "panel.py")
    assert wires(built) == {("P", "TB:1", "P"), ("TB:3", "R1:A1", "P"), ("N1", "R1:A2", "N1")}


def test_a_derived_number_is_keyed_by_a_device_pin(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, CHAIN, "panel.py")
    # The first wire of the point runs between two terminals.
    assert ferrule.new_numbers(built) == {"R1:A1": "1"}


def test_an_or_of_two_points_on_terminals_is_no_meeting(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, OR_POINTS, "panel.py")
    assert "rows-joined" not in {f.code for f in built.findings}


def test_the_or_hint_shows_a_form_that_builds(tmp_path: Path) -> None:
    text = panel(
        f"{TB}\n{LS1.replace('LS1', 'PB')}\n"
        'C1 = Contactor("C1", aux="NO").pin(Return, N1)\n'
        'L2, L3, PE = Rail("L2"), Rail("L3"), Rail("PE", earth=True)\n'
        'MTR1 = Motor("MTR1").pin(Earth, PE)',
        "with power(P):\n    with wire(PB, TB[3]) as B: ...\n"
        "    with wire(Or(C1.aux, B)): load(C1)\n"
        "with power(P, L2, L3):\n    with wire(C1): load(MTR1)",
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []
    assert {("PB:2", "TB:3", "1"), ("C1:53", "C1:A1", "1")} <= wires(built)


def test_a_strip_without_a_list_is_as_before(tmp_path: Path) -> None:
    _, built = build_text(
        tmp_path, panel(f'TB = Strip("TB")\n{R1N}', "with power(P): load(R1)"), "panel.py"
    )
    assert built.findings == []


# ── two circuits ────────────────────────────────────────────────────────

# Two rows bring different circuits to one place. The last item names the terminals of the place.
TWO_CIRCUITS = {
    "one terminal": (
        f"{TB}\n{LS1}\n{LS2}\n{R1N}",
        "with power(P):\n    with wire(LS1): feed(TB[1])\n    with wire(LS2): feed(TB[1])\n"
        "with power(TB[1]): load(R1)",
        "TB:1",
    ),
    "passing through": (
        f"{TB}\n{LS1}\n{R1N}\n{R2N}",
        "with power(P):\n    with wire(LS1, TB[1]): load(R1)\n    with wire(TB[1]): load(R2)",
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
    "past a fuse": (
        f"{TB}\n{FU1}\n{R1N}",
        "with power(P):\n    with wire(FU1): feed(TB[1])\n    feed(TB[1])\n"
        "with power(TB[1]): load(R1)",
        "TB:1",
    ),
}
TWO_CIRCUIT_TEXTS = {name: panel(*case[:2]) for name, case in TWO_CIRCUITS.items()}


@pytest.mark.parametrize("name", TWO_CIRCUITS)
def test_two_circuits_on_one_place(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, TWO_CIRCUIT_TEXTS[name], "panel.py")
    (joined,) = [f for f in built.findings if f.level == "error"]
    pins = TWO_CIRCUITS[name][2]
    assert joined.code == "rows-joined"
    assert joined.problem == (
        f"These rows come from different points, and {pins} would connect them."
    )
    assert len(joined.frames) == 2
    # The build leaves the rows out, so no point has two rails.
    assert all(len(p.rails) < 2 for p in built.points)


# Two circuits reach CR1's common, and one of them comes through a terminal.
FORM_C = "from dataclasses import dataclass\n" + panel(
    f'{TB}\n{LS1}\n{LS2}\nCR1 = FormC("CR1").pin(Return, N1)\n{R1N}\n{R2N}',
    "with power(P):\n    load(CR1.coil)\n    with wire(LS1): feed(TB[1])\n"
    "    with wire({other}): feed(~CR1.contact)\n"
    "with power(TB[1]): feed(CR1.contact)\n"
    "with power(CR1.contact): load(R1)\nwith power(~CR1.contact): load(R2)",
).replace(
    "MAIN = ",
    "@dataclass(kw_only=True)\nclass FormC(Device):\n"
    '    coil = Load("A1", Return("A2"), default=True)\n'
    '    contact = Contact(no=("11", "14"), nc=("11", "12"))\nMAIN = ',
    1,
)
OTHER_CIRCUIT = FORM_C.format(other="LS2")
SAME_CIRCUIT = FORM_C.replace("wire({other})", "power(TB[1])")


def test_a_terminal_passes_its_circuit_on(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, OTHER_CIRCUIT, "panel.py")
    assert "rows-joined" in {f.code for f in built.findings}
    assert ends(built, "CR1:11") == []
    _, built = build_text(tmp_path, SAME_CIRCUIT, "panel.py")
    assert "rows-joined" not in {f.code for f in built.findings}


def test_contactors_cannot_meet_at_a_terminal(tmp_path: Path) -> None:
    text = panel(
        THREE.replace("\nCB1", '\nC2 = Contactor("C2").pin(Return, N1)\nCB1'),
        "with power(L1, L2, L3):\n    with wire(C1) as (A, B, C): ...\n"
        "with power(L3, L2, L1):\n    with wire(C2) as (D, E, F): ...\n"
        "for point, n in zip((A, B, C, D, E, F), (1, 2, 3, 1, 2, 3)):\n"
        "    with power(point): feed(TB[n])\n"
        "with power(TB[1], TB[2], TB[3]): load(MTR1)",
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert [f.code for f in built.findings].count("rows-joined") == 3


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
        f"{BANKS}\n{R1.replace('.unused', '.pin(Return, TB.N).unused')}",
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
        f'L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")\n{TB}',
        "with power(L1, L2, L3): feed(TB[1])",
        "line-count",
        9,
        "TB[1]",
        "as (A, B, C)",
    ),
    "bare strip of banks": (
        f'TB = Strip("TB", [Bank("P", 2)])\n{LS1}\n{R1N}',
        "with power(P):\n    with wire(LS1, TB): load(R1)",
        "bare-strip",
        11,
        "TB",
        "terminal or bank: TB.P",
    ),
    "bare strip in a feed": (
        f"{TB}\n{LS1}",
        "with power(P):\n    with wire(LS1): feed(TB)",
        "bare-strip",
        10,
        "TB",
        "TB[1] to TB[4]",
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
        "LS1",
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
    "in an Or": (
        f"{TB}\n{LS1}\n{LS2}\n{R1N}",
        "with power(P):\n    with wire(Or(LS1, And(LS2, TB[1]))): load(R1)",
        "terminal-in-or",
        12,
        "And(LS2, TB[1])",
        "Or(C1.aux, B)",
    ),
    "tag of a device": (
        f'TB = Strip("R1", [Terminals(1)])\n{R1N}',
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
    assert errors == ([] if code == "not-started" else [code])


@pytest.mark.parametrize(
    ("items", "hint"),
    [
        ('Bank("A", 2), Comb()', "between two Bank()"),
        ('Comb(), Bank("A", 2)', "between two Bank()"),
        ('Bank("A", 2), Comb(), Terminals(2)', "between two Bank()"),
        ("Terminals(0)", "Terminals(10)"),
        ("4", "Terminals(...)"),
        ('Bank("A", 4), Bank("A", 2)', "its own name"),
    ],
)
def test_mistake_in_the_list(tmp_path: Path, items: str, hint: str) -> None:
    text = panel(f'{R1N}\nTX = Strip("TX", [{items}])', "with power(P): load(R1)")
    path, built = build_any(tmp_path, text)
    assert codes(built) == [("strip-item", 7)]
    assert hint in found(built.findings, "strip-item", path, 7).hint


def test_two_strips_with_one_tag_in_two_locations(tmp_path: Path) -> None:
    text = panel(
        f"{TB}\n{R1N}",
        "with power(P):\n    with wire(TB[1]): load(R1)",
        'with Location("Field"): TX = Strip("TB", [Terminals(1)])\n',
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [("duplicate-tag", 11)]


@pytest.mark.parametrize(
    ("line", "label", "hint"),
    [
        ("TB[14]", "TB has no TB[14]", "TB[11] to TB[13]"),
        ("TB[0]", "TB has no TB[0]", "TB.P, TB.N"),
        ("TB['P']", "TB has no TB['P']", "TB.P, TB.N"),
        ("TB.Q", "TB has no TB.Q", "TB.P, TB.N"),
        ("TB[7]", "terminal 7 is in the bank N", "write TB.N"),
        ('T2 = Strip("T2"); T2[1]', "T2 has no T2[1]", 'Strip("T2", [Terminals(10)])'),
        ('Strip("T2", [Bank("tag", 2)])', "a bank can't be called 'tag'", "short Python name"),
        ('Strip("T2", [Bank("24V", 2)])', "a bank can't be called '24V'", "short Python name"),
    ],
)
def test_unknown_name_stops_the_run(tmp_path: Path, line: str, label: str, hint: str) -> None:
    with pytest.raises(RecordError) as caught:
        build_text(tmp_path, panel(f"{BANKS}\n{line}", "pass"), "panel.py")
    assert caught.value.finding.frames[0].label == label
    assert hint in caught.value.finding.hint


@pytest.mark.parametrize(("wires", "codes"), [(2, ["terminal-full"]), (3, []), (4, [])])
@pytest.mark.parametrize("name", ["TB[1]", "TB"])
def test_a_strip_says_how_many_wires_a_terminal_accepts(
    tmp_path: Path, name: str, wires: int, codes: list[str]
) -> None:
    declare = f'TB = Strip("TB", [Terminals(4, wires={wires})])\n{R1N}\n{R2N}'
    row = f"with power(P):\n    with wire({name}):\n        load(R1)\n        load(R2)"
    _, built = build_any(tmp_path, panel(declare, row))
    assert [f.code for f in built.findings] == codes


@pytest.mark.parametrize("wires", ["0", "True", "'4'"])
def test_wires_is_a_number(tmp_path: Path, wires: str) -> None:
    text = f'TB = Strip("TB", [Terminals(4, wires={wires}), Terminals(2)])\n{R1N}'
    row = "with power(P):\n    with wire(TB[1], TB[5]): load(R1)"
    _, built = build_any(tmp_path, panel(text, row))
    assert [f.code for f in built.findings] == ["strip-item"]


def test_a_bare_strip_accepts_the_smallest_number_of_wires(tmp_path: Path) -> None:
    text = f'TB = Strip("TB", [Terminals(1), Terminals(2, wires=4)])\n{R1N}\n{R2N}'
    row = "with power(P):\n    with wire({}):\n        load(R1)\n        load(R2)"
    _, built = build_any(tmp_path, panel(text, row.format("TB")))
    (finding,) = built.findings
    assert "a bare TB accepts 2" in finding.message
    assert "name a terminal that accepts more" in finding.hint
    _, built = build_any(tmp_path, panel(text, row.format("TB[2]")))
    assert built.findings == []
