"""A row that names one terminal of a bank: `feed(X1["1.1"])`, `X4[3]`, `TB.GND`.

The wire lands on that terminal, and the terminal is on the bank's point.
test_resolve.py builds the texts in GOOD with their rows in other orders.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from refused import refused
from test_banks import loads
from test_build import found
from test_cables import drawing, pairs
from test_ret import LS1, R1, R2, panel
from test_strips import M1, R1N, START, build_any, wires
from test_terminals import again, lock_of, picks
from texts import printed, without_apart

import ferrule
from ferrule.wirelist import wire_list

# The bank A has two terminals marked 3, and one each marked 1.1, GND and U/V.
STRIP = 'A=Bank([3, 3, "1.1", "GND", "U/V"]), T=Terminals([9])'
# The end of each hint of `terminal-full`.
ONE_PER_CLAMP = (
    "one wire per clamp is shop practice: join two wires in a twin ferrule, or jumper to "
    "the next terminal"
)

# A terminal of a bank in feed(), power(), a wire() header, ret= and .pin().
EVERY_VERB = panel(
    'TB = Strip("TB", A=Bank([1, 1, 2]), B=Bank(["B1", "B2"]), N=Bank(["N1", "N2"]))\n'
    f"{LS1}\n{R1}\n{R2}\nR2.pin(Return, TB.N2)",
    "with power(P): feed(TB[1])\n"
    "with power(TB[2], ret=TB.N1):\n"
    "    with wire(LS1.no, TB.B1): load(R1)\n"
    "with power(TB.B2): load(R2)\n"
    "with power(N1): feed(TB.N2)",
)
# Rows draw the wire between two terminals of the bank twice, once in each direction.
LOOP = (
    loads(STRIP, 1)
    + '    with power(TB["1.1"]): feed(TB.GND)\n'
    + '    with power(TB.GND): feed(TB["1.1"])\n'
)
# Screws of R1 and R2 lead back to the bank N, as in test_screws.py.
SCREWS = panel(
    f'TB = Strip("TB", N=Bank(8))\n{R1}\n{R2}',
    "with power(P): feed(TB[1])\n"
    "with power(TB[2], ret=N1): load(R1)\n"
    'with power(R1["A1"], ret=N1): load(R2)\n'
    'with power(R2["A1"]): feed(TB[8])',
)
CABLE = drawing(
    f'TB = Strip("TB", A=Bank(["1.1", "1.2"]))\n{R1N}',
    'with power(P): feed(TB["1.1"])\nwith power(TB["1.2"]):\n    with wire(CBL1[1]): load(R1)',
)
JUMPERED = panel(
    'TB = Strip("TB", N=Bank(["N1", "N2"]))\n'
    "from ferrule.hardware.automationdirect import RS4N_DE\n"
    'K = RS4N_DE("K").pin("1..4", TB.N2, jumpered=True)'
    '.spare("ch[1]", "ch[2]", "ch[3]", "ch[4]")',
    "with power(N2): feed(TB.N1)\n"
    "with power(P):\n"
    "    load(K.coil[1])\n"
    "    load(K.coil[2])\n"
    "    load(K.coil[3])\n"
    "    load(K.coil[4])",
)


def or_ends(*branches: str) -> str:
    """Return a drawing whose Or has *branches*, which end on the terminals of the bank B."""
    return panel(
        f'TB = Strip("TB", T=Terminals(2), B=Bank(["B1", "B2"]))\n{LS1}\n{M1}\n{START}',
        f"with power(P):\n    with wire(TB[1], LS1.no, Or({', '.join(branches)})): load(M1)",
    )


START_B2, SEAL_B1 = "And(START.no, TB.B2)", "And(M1.contact, TB.B1)"
# Two branches of one Or meet at the bank B, as they do in test_strips.py when the rows name TB.B.
OR_ENDS = {
    "or": or_ends(START_B2, SEAL_B1),
    "or, other order": or_ends(SEAL_B1, START_B2),
}
GOOD = {
    "every verb": EVERY_VERB,
    "loop": LOOP,
    "screws": SCREWS,
    "cable": CABLE,
    "jumpered run": JUMPERED,
    "repeated marking": loads("A=Bank([3, 3])", 3).replace("TB.A", "TB[3]"),
    "named and picked": loads("A=Bank(2)", 3).replace("feed(TB.A)", "feed(TB[1])"),
    "own name": loads('A=Bank(["A"] * 2)', 1).replace("feed(TB.A)", 'feed(TB["A"])'),
}


def ends(built: ferrule.BuiltProject) -> set[tuple[str, str]]:
    return {(a, b) for a, b, _ in wires(built)}


@pytest.mark.parametrize("text", GOOD.values(), ids=GOOD)
def test_a_good_drawing_has_no_finding(tmp_path: Path, text: str) -> None:
    _, built = build_any(tmp_path, text)
    assert without_apart(built.findings) == []


@pytest.mark.parametrize("text", GOOD.values(), ids=GOOD)
def test_a_second_build_changes_nothing(tmp_path: Path, text: str) -> None:
    path, built = build_any(tmp_path, text)
    ferrule.write_lock(built)
    second = ferrule.build(ferrule.record(path))
    assert wire_list(second) == wire_list(built)
    assert picks(second) == picks(built)
    assert not ferrule.write_lock(second)
    assert without_apart(second.findings) == []


# ── how a row names the terminal ────────────────────────────────────────


@pytest.mark.parametrize(
    ("item", "terminal"),
    [
        ('TB["1.1"]', "TB:1.1"),
        ("TB[3]", "TB:3"),
        ("TB.GND", "TB:GND"),
        ("TB.U_V", "TB:U/V"),
    ],
)
def test_the_wire_lands_on_the_terminal_that_the_row_names(
    tmp_path: Path, item: str, terminal: str
) -> None:
    _, built = build_any(tmp_path, loads(STRIP, 1).replace("feed(TB.A)", f"feed({item})"))
    assert built.findings == []
    assert ("P", terminal) in ends(built)
    # The other wire on the bank still gets a terminal from the build.
    assert picks(built) == {"TB:A R1:A1": 3}
    # The terminal is on the bank's point.
    (point,) = [p for p in built.points if "TB:A" in printed(p.pins)]
    assert "R1:A1" in printed(point.pins)


@pytest.mark.parametrize(
    ("items", "item", "label", "hint"),
    [
        (STRIP, 'TB["GND"]', "TB has no TB['GND']", "write TB.GND"),
        (STRIP, 'TB["3"]', "TB has no TB['3']", "write TB[3]"),
        (STRIP, 'TB[9, "1.1"]', "TB has no TB[9, '1.1']", 'write (TB[9], TB["1.1"])'),
        (STRIP, "TB.U", "TB has no TB.U", "name one terminal or bank: TB.A, TB[9]"),
        (
            "A=Bank(['U/V', 'U-V'])",
            "TB.U_V",
            "U/V and U-V would both be TB.U_V",
            'write TB["U/V"] or TB["U-V"]',
        ),
        (
            "A=Bank(['U/V', 'U-V', 'U_V'])",
            "TB.U_V",
            "U/V, U-V and U_V would all be TB.U_V",
            'write TB["U/V"] or TB["U-V"] or TB["U_V"]',
        ),
    ],
)
def test_a_name_that_the_bank_does_not_have(
    tmp_path: Path, items: str, item: str, label: str, hint: str
) -> None:
    caught = refused(build_any(tmp_path, loads(items, 1).replace("feed(TB.A)", f"feed({item})")))
    assert caught.code == "unknown-part"
    assert caught.frames[0].label == label
    assert caught.hint == hint


@pytest.mark.parametrize(
    ("items", "item", "terminal", "picked"),
    [
        # The dot name N_PE is the bank's, so the marking N/PE is written in brackets.
        ("N_PE=Bank(2), A=Bank(['N/PE'])", 'TB["N/PE"]', "TB:N/PE", "N/PE"),
        # A marking may be the name of its own bank. TB.A is the bank.
        ('A=Bank(["A"] * 2)', 'TB["A"]', "TB:A", "A"),
        ('A=Bank(["A", "B"])', 'TB["A"]', "TB:A", "A"),
        ('A=Bank(["A", "B"])', "TB.B", "TB:B", "A"),
    ],
)
def test_a_marking_in_brackets(
    tmp_path: Path, items: str, item: str, terminal: str, picked: str
) -> None:
    _, built = build_any(tmp_path, loads(items, 1).replace("feed(TB.A)", f"feed({item})"))
    assert built.findings == []
    assert ("P", terminal) in ends(built)
    assert picks(built) == {"TB:A R1:A1": picked}


def test_a_terminal_in_each_place_a_row_starts_or_ends(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, EVERY_VERB)
    assert built.findings == []
    assert ends(built) == {
        ("P", "TB:1"),
        ("TB:2", "LS1:13"),
        ("LS1:14", "TB:B1"),
        ("TB:B1", "R1:A1"),
        ("TB:B2", "R2:A1"),
        ("N1", "TB:N2"),
        ("TB:N1", "R1:A2"),
        ("TB:N2", "R2:A2"),
    }
    assert built.terminals == []


def test_two_lines_on_one_bank(tmp_path: Path) -> None:
    text = loads(STRIP, 1).replace("feed(TB.A)", 'feed((TB["1.1"], TB.GND))')
    path, built = build_any(tmp_path, text.replace("power(P)", "power(P, N1)", 1))
    finding = found(built.findings, "line-count", path, 9)
    assert finding.frames[0].label == (
        'names TB["1.1"] and TB.GND for 2 lines, and they are on one bank'
    )
    assert finding.hint == 'the row has 2 lines, and this is 1 place: TB["1.1"]. Add 1'


# ── room ────────────────────────────────────────────────────────────────


def named(items: str, n: int, item: str) -> str:
    """Return the drawing of `loads()`, with each wire on the bank A on the terminal *item*."""
    return loads(items, n).replace("TB.A", item)


def test_a_repeated_marking_is_any_terminal_with_it(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, named("A=Bank([3, 3])", 3, "TB[3]"))
    assert built.findings == []
    path, built = build_any(tmp_path, named("A=Bank([3, 3])", 4, "TB[3]"))
    (finding,) = built.findings
    assert finding.code == "terminal-full"
    assert (
        finding.problem == "TB has 2 terminals marked 3. They have 5 wires, and room for 4 wires."
    )
    assert finding.hint == (
        f"{ONE_PER_CLAMP}. Or add terminals to TB.A, or write wires=3 in its Bank(...) if the "
        "part accepts that many"
    )


@pytest.mark.parametrize(
    ("items", "n", "item", "problem", "wires"),
    [
        ("A=Bank([3, 4])", 2, "TB[3]", "TB:3 has 3 wires, and it has room for 2 wires.", 3),
        (
            "A=Bank([3, 4]), J=Comb(), B=Bank(1)",
            1,
            "TB[4]",
            "TB:4 has 2 wires, and it has room for 1 wire. A comb takes the place of a wire.",
            3,
        ),
        (
            "A=Bank([3, 4], wires=1), J=Comb(), B=Bank(1)",
            1,
            "TB[4]",
            "TB:4 has 2 wires, and it has no room. A comb takes the place of a wire.",
            3,
        ),
    ],
)
def test_a_full_terminal(
    tmp_path: Path, items: str, n: int, item: str, problem: str, wires: int
) -> None:
    _, built = build_any(tmp_path, named(items, n, item))
    (finding,) = [f for f in built.findings if f.code == "terminal-full"]
    # Too many wires on a terminal is a warning.
    assert finding.level == "warning"
    assert finding.problem == problem
    assert finding.hint == (
        f"{ONE_PER_CLAMP}. Or name another terminal of TB.A, write TB.A so that the build picks "
        f"one, or write wires={wires} in its Bank(...) if the part accepts that many"
    )
    # Each wire on the terminal has a frame: the feed() and each load().
    assert len(finding.frames) == n + 1
    # The wires stay on the terminal that the rows name.
    assert ("P", f"TB:{item[3]}") in ends(built)


def test_a_named_wire_takes_its_room_first(tmp_path: Path) -> None:
    # TB[1] keeps room for one more wire, and the build picks for three.
    _, built = build_any(tmp_path, GOOD["named and picked"])
    assert picks(built) == {"TB:A R1:A1": 1, "TB:A R2:A1": 2, "TB:A R3:A1": 2}
    # A fourth wire finds no room. The named wire keeps its terminal.
    text = loads("A=Bank(2)", 4).replace("feed(TB.A)", "feed(TB[1])")
    _, built = build_any(tmp_path, text)
    assert [f.code for f in built.findings] == ["strip-too-small"]
    assert ("P", "TB:1") in ends(built)


def test_a_named_wire_takes_the_room_of_a_lock_entry(tmp_path: Path) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[terminals]\n"TB:A R1:A1" = "1"\n"TB:A R2:A1" = "1"\n', encoding="utf-8")
    text = loads("A=Bank(2)", 2).replace("feed(TB.A)", "feed(TB[1])")
    _, built = build_any(tmp_path, text)
    (error,) = built.errors
    assert (error.code, error.where.file, error.where.line) == ("lock-terminal", str(lock), 3)
    assert ("P", "TB:1") in ends(built)


# ── the lock ────────────────────────────────────────────────────────────


def test_the_lock_has_no_entry_for_a_named_wire(tmp_path: Path) -> None:
    text = loads("A=Bank(2)", 2).replace("feed(TB.A)", "feed(TB[2])")
    assert lock_of(tmp_path, text) == {"TB:A R1:A1": 1, "TB:A R2:A1": 2}
    assert "TB:A P" not in (tmp_path / "ferrule.lock").read_text(encoding="utf-8")


def test_an_entry_for_a_wire_that_a_row_now_names(tmp_path: Path) -> None:
    text = loads("A=Bank(2)", 3)
    assert lock_of(tmp_path, text) == {
        "TB:A P": 1,
        "TB:A R1:A1": 1,
        "TB:A R2:A1": 2,
        "TB:A R3:A1": 2,
    }
    # The entry for P takes no room, so the others keep their terminals.
    built = again(tmp_path, text.replace("feed(TB.A)", "feed(TB[1])"))
    (warning,) = built.findings
    assert warning.code == "lock-stale"
    assert warning.frames[0].label == "a row names the terminal of this wire now"
    assert warning.hint == (
        "the build no longer picks this terminal, so delete the entry with "
        f'ferrule unlock "{built.file}" --table terminals "TB:A P"'
    )
    assert picks(built) == {"TB:A R1:A1": 1, "TB:A R2:A1": 2, "TB:A R3:A1": 2}


# ── wires between terminals of one bank, and other places ───────────────


def test_a_wire_between_two_terminals_of_one_bank(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, LOOP)
    assert built.findings == []
    (loop,) = [
        w
        for w in built.wires
        if {str(w.start), str(w.end)} == {"TB:1.1", "TB:GND"} and w.kind == "wire"
    ]
    assert loop.point == next(p.id for p in built.points if "TB:A" in printed(p.pins))


def test_a_wire_from_the_bank_repeats_one_from_its_terminal(tmp_path: Path) -> None:
    # Both rows land on R1:A1 from the bank A, and one of them names TB[3].
    text = loads(STRIP, 1) + "    with power(TB[3]): load(R1)\n"
    _, built = build_any(tmp_path, text)
    assert built.findings == []
    assert [(a, b) for a, b in ends(built) if b == "R1:A1"] == [("TB:3", "R1:A1")]
    # Only the wire from P gets a terminal from the build.
    assert picks(built) == {"TB:A P": 3}


def test_two_terminals_of_one_bank_to_one_pin_are_two_wires(tmp_path: Path) -> None:
    text = loads(STRIP, 1).replace("power(TB.A)", "power(TB[3])")
    text += '    with power(TB["1.1"]): load(R1)\n'
    _, built = build_any(tmp_path, text)
    assert built.findings == []
    assert sorted(a for a, b in ends(built) if b == "R1:A1") == ["TB:1.1", "TB:3"]


def test_named_terminals_in_a_loop_of_screws(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, SCREWS)
    assert {("P", "TB:1"), ("TB:2", "R1:A1"), ("R1:A1", "R2:A1"), ("R2:A1", "TB:8")} <= ends(built)


def test_a_cable_core_from_a_named_terminal(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, CABLE)
    assert pairs(built) == ["CBL1:1 R1:A1", "CBL1:1 TB:1.2", "N1 R1:A2", "P TB:1.1"]


def test_a_jumpered_run_from_a_named_terminal(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, JUMPERED)
    assert {("N2", "TB:N1"), ("TB:N2", "K:1")} <= ends(built)


@pytest.mark.parametrize("text", OR_ENDS.values(), ids=OR_ENDS)
def test_an_or_whose_branches_end_on_one_bank(tmp_path: Path, text: str) -> None:
    _, built = build_any(tmp_path, text)
    # The branches of one Or meet on the bank, so there is no paths-meet warning.
    assert built.findings == []
    # Each branch lands on its own terminal, and the line leaves from the first one.
    on_b = {(a, b) for a, b in ends(built) if "TB:B" in a + b}
    assert on_b == {("START:14", "TB:B2"), ("M1:14", "TB:B1"), ("TB:B1", "M1:A1")}


@pytest.mark.parametrize("order", [1, -1])
def test_an_or_that_ends_on_a_bank_terminal_and_a_separate_one(tmp_path: Path, order: int) -> None:
    # The seal-in ends on TB:1 and START on TB:B2. The joining wire and the wire that
    # leaves the Or go to the bank, so B2 keeps room and nothing is full.
    branches = ", ".join(["And(START.no, TB.B2)", "And(M1.contact, TB[1])"][::order])
    text = panel(
        f'TB = Strip("TB", T=Terminals(3), B=Bank(["B1", "B2", "B3"]))\n{LS1}\n{M1}\n{START}',
        f"with power(P):\n    with wire(TB[3], LS1.no, Or({branches})): load(M1)",
    )
    _, built = build_any(tmp_path, text)
    assert built.findings == []
    assert ("START:14", "TB:B2") in ends(built)
    assert sum("TB:B2" in (a, b) for a, b in ends(built)) == 1


@pytest.mark.parametrize("order", [1, -1])
def test_an_or_that_ends_on_a_bank_terminal_and_a_part(tmp_path: Path, order: int) -> None:
    # START ends on TB:B2 and the seal-in on M1.contact. The wire that joins them goes
    # to the bank, so B2 has only the two wires that the drawing puts on it.
    branches = ", ".join(["And(START.no, TB.B2)", "M1.contact"][::order])
    text = panel(
        f'TB = Strip("TB", T=Terminals(3), B=Bank(["B1", "B2", "B3"]))\n{LS1}\n{M1}\n{START}\n{R2}',
        f"with power(P):\n    with wire(TB[3], LS1.no, Or({branches})): load(M1)\n"
        "with power(TB.B2, ret=N1): load(R2)",
    )
    _, built = build_any(tmp_path, text)
    assert built.findings == []
    assert sum("TB:B2" in (a, b) for a, b in ends(built)) == 2
