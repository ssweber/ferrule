"""Banks that say how many wires each terminal accepts, or list the markings of their terminals.

test_resolve.py builds the texts in GOOD with their rows in other orders.
"""

from __future__ import annotations

import re
from collections import Counter
from itertools import permutations
from pathlib import Path

import pytest
from test_build import codes, found
from test_ret import LS1, R1, panel
from test_strips import GOOD as STRIP_GOOD
from test_strips import LS2, MISTAKE_TEXTS, TWO_CIRCUIT_TEXTS, build_any, wires
from test_terminals import GOOD as PICK_GOOD
from test_terminals import again, lock_of, picks

import ferrule
from ferrule.built import BuiltProject, BuiltWire
from ferrule.wirelist import wire_list


def relays(n: int) -> str:
    return "\n".join(R1.replace("R1", f"R{i}") for i in range(1, n + 1)).replace(
        ".spare", ".pin(Return, N1).spare"
    )


def loads(items: str, n: int, joins: str = "") -> str:
    """Return a drawing with the strip TB of *items* on line 6, and n + 1 wires on its bank A."""
    rows = "".join(f"    load(R{i})\n" for i in range(1, n + 1))
    return panel(
        f'TB = Strip("TB", {items})\n{relays(n)}',
        f"with power(P): feed(TB.A)\n{joins}with power(TB.A):\n{rows}",
    )


def on_a(built: ferrule.BuiltProject, n: int) -> list[int | str]:
    """Return the terminals of the wire from P and of the wires to the *n* relays."""
    got = picks(built)
    return [got[f"TB:A {end}"] for end in ("P", *(f"R{i}:A1" for i in range(1, n + 1)))]


JOIN = "with power(TB.A): feed(TB.B)\n"
GOOD = {
    "wires": loads("A=Bank(2, wires=4)", 7),
    "repeat": loads("A=Bank([3] * 4)", 7),
    "dots": loads('A=Bank(["1.1", "2.1", "3.1"])', 5),
    "repeat apart": loads('A=Bank(["U", "V", "U"])', 5),
    "comb": loads("A=Bank([3, 3]), J=Comb(), B=Bank([4], wires=4)", 5),
    "joined by a wire": loads("A=Bank([3], wires=3), B=Bank([4, 4])", 4, JOIN).replace(
        "    load(R4)", "with power(TB.B): load(R4)"
    ),
    "a separate terminal": panel(
        'TB = Strip("TB", A=Bank([30, 30], wires=3), T=Terminals(2))\n' + f"{LS1}\n{relays(1)}",
        "with power(P): feed(TB.A)\nwith power(TB.A):\n    with wire(LS1.no, TB[3]): load(R1)",
    ),
}


@pytest.mark.parametrize("text", GOOD.values(), ids=GOOD)
def test_a_second_build_changes_nothing(tmp_path: Path, text: str) -> None:
    path, built = build_any(tmp_path, text)
    assert built.findings == []
    assert ferrule.write_lock(built)
    second = ferrule.build(ferrule.record(path))
    assert wire_list(second) == wire_list(built)
    assert picks(second) == picks(built)
    assert {t.origin for t in second.terminals} == {"lock"}
    assert not ferrule.write_lock(second)
    assert second.findings == []


# ── a drawing with a counted bank, and with a list ──────────────────────


def listed(text: str, repeat: bool) -> tuple[str, dict[str, str]]:
    """Return *text* with a list in each X=Bank(n), and the marking of each bank terminal.

    The terminals of one bank have one marking if *repeat* is true.
    """
    marks: dict[str, str] = {}

    def strip(line: re.Match[str]) -> str:
        place = 1

        def item(part: re.Match[str]) -> str:
            nonlocal place
            size = int(part[2])
            spots = range(place, place + size)
            place += size
            if "Terminals" in part[1]:
                return part[0]
            own = [f"{spots[0] if repeat else n}.1" for n in spots]
            marks.update(
                {f"{line[1]}:{n}": f"{line[1]}:{m}" for n, m in zip(spots, own, strict=True)}
            )
            return f"{part[1]}{own}"

        return re.sub(r"(\w=Bank\(|\w+=Terminals\()(\d+)", item, line[0])

    return re.sub(r'Strip\("(\w+)".*', strip, text), marks


BANK_TWINS = {
    f"{kind}, {name}": text
    for kind, texts in {
        "strip": STRIP_GOOD,
        "pick": PICK_GOOD,
        "mistake": MISTAKE_TEXTS,
        "two circuits": TWO_CIRCUIT_TEXTS,
    }.items()
    for name, text in texts.items()
    # The banks of "three strips" are on three strips that one line declares.
    if re.search(r'Strip\("TB".*\w=Bank\(\d', text)
}


@pytest.mark.parametrize("repeat", [True, False])
@pytest.mark.parametrize("name", BANK_TWINS)
def test_a_list_changes_only_what_is_printed(tmp_path: Path, name: str, repeat: bool) -> None:
    text, marks = listed(BANK_TWINS[name], repeat)
    assert marks
    _, counted = build_any(tmp_path, BANK_TWINS[name])
    _, other = build_any(tmp_path, text)

    def end(node: str) -> str:
        return marks.get(node, node)

    assert [(end(a), end(b)) for _, a, b, *_ in wire_list(counted)] == [
        (a, b) for _, a, b, *_ in wire_list(other)
    ]
    assert len(other.points) == len(counted.points)
    assert [(f.code, f.level) for f in other.findings] == [
        (f.code, f.level) for f in counted.findings
    ]


def test_the_drawings_compared_have_banks() -> None:
    assert len(BANK_TWINS) > 5


# ── how many wires fit ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("items", "room", "each"),
    [
        ("A=Bank(2)", 4, "2 wires"),
        ("A=Bank(2, wires=4)", 8, "4 wires"),
        ("A=Bank(2, wires=1)", 2, "1 wire"),
        ("A=Bank([3, 3, 3])", 6, "2 wires"),
        ("A=Bank([3, 3, 3], wires=3)", 9, "3 wires"),
        ('A=Bank(["U", "V", "U"])', 6, "2 wires"),
        ("A=Bank([1, 1, 2]), T=Terminals([9], wires=8)", 6, "2 wires"),
        # The comb uses one place, and the bank B has one wire for two terminals.
        ("A=Bank([3, 3]), J=Comb(), B=Bank([4, 4], wires=1)", 4, "1 or 2 wires"),
        ("A=Bank([3, 3], wires=1), J=Comb(), B=Bank([4, 4], wires=4)", 8, "1 or 4 wires"),
    ],
)
def test_terminals_times_wires_fit(tmp_path: Path, items: str, room: int, each: str) -> None:
    _, built = build_any(tmp_path, loads(items, room - 1))
    assert built.findings == []
    path, built = build_any(tmp_path, loads(items, room))
    finding = found(built.findings, "strip-too-small", path, path.read_text().count("\n"))
    comb = "Comb" in items
    problem = (
        "TB:A and TB:B have no room for 1 wire end." if comb else "TB:A has no room for 1 wire."
    )
    its = "their" if comb else "its"
    assert (finding.level, finding.problem) == ("warning", problem)
    assert finding.hint.endswith(f"each of {its} terminals accepts {each}")
    assert codes(built) == [("strip-too-small", finding.where.line)]
    assert ("TB:A", f"R{room}:A1") in {(a, b) for a, b, _ in wires(built)}


FULL = {
    # The drawing of issue 545.
    "a comb": (
        "A=Bank(1), J=Comb(), B=Bank(1)",
        "",
        "AAB",
        "TB:A and TB:B have no room for 2 wire ends.",
        "make one of the banks larger, or write a larger wires= if the part accepts more; "
        "each of their terminals accepts 2 wires",
    ),
    "a wire": (
        "A=Bank(1), B=Bank(1, wires=1)",
        "with power(TB.A): feed(TB.B)",
        "AAB",
        "TB:A and TB:B have no room for 3 wire ends.",
        "make one of the banks larger, or write a larger wires= if the part accepts more; "
        "each of their terminals accepts 1 or 2 wires",
    ),
    # The wire that joins the two banks finds no room at both ends.
    "a wire with no room at both ends": (
        "A=Bank(1, wires=1), J=Comb(), B=Bank(1, wires=1)",
        "with power(TB.A): feed(TB.B)",
        "B",
        "TB:A and TB:B have no room for 4 wire ends.",
        "make one of the banks larger, or write a larger wires= if the part accepts more; "
        "each of their terminals accepts 1 wire",
    ),
    # The feed takes the terminal of the bank A. The other two banks have room, but the wires
    # that join A to them can't move there.
    "one full bank": (
        "A=Bank(1, wires=1), B=Bank(3), C=Bank(3)",
        "with power(TB.A): feed(TB.B)\nwith power(TB.A): feed(TB.C)",
        "BC",
        "TB:A has no room for 2 wires.",
        "make the bank larger, or write a larger wires= if the part accepts more; "
        "each of its terminals accepts 1 wire",
    ),
}


@pytest.mark.parametrize(("items", "joins", "banks", "problem", "hint"), FULL.values(), ids=FULL)
def test_joined_banks_get_one_finding_in_each_order_of_the_rows(
    tmp_path: Path, items: str, joins: str, banks: str, problem: str, hint: str
) -> None:
    rows = ["with power(P): feed(TB.A)", *joins.splitlines()]
    rows += [f"with power(TB.{bank}): load(R{n})" for n, bank in enumerate(banks, 1)]
    for order in permutations(rows):
        text = panel(f'TB = Strip("TB", {items})\n{relays(len(banks))}', "\n".join(order))
        _, built = build_any(tmp_path, text)
        found = [(f.code, f.problem, f.hint) for f in built.findings]
        assert found == [("strip-too-small", problem, hint)], order


def test_a_mistake_in_wires_leaves_the_bank_out_of_the_hint(tmp_path: Path) -> None:
    items = 'TB = Strip("TB", A=Bank(1), J=Comb(), B=Bank(1, wires=0)).spare(2)'
    rows = "with power(P): feed(TB.A)\n" + "".join(
        f"with power(TB.A): load(R{n})\n" for n in (1, 2)
    )
    _, built = build_any(tmp_path, panel(f"{items}\n{relays(2)}", rows))
    (hint,) = [f.hint for f in built.findings if f.code == "strip-too-small"]
    assert hint.endswith("each of their terminals accepts 2 wires")


def test_the_build_goes_round_the_terminals(tmp_path: Path) -> None:
    for items, expected in {
        "A=Bank(2, wires=3)": [1, 1, 2, 1, 2, 2],
        "A=Bank([30, 20], wires=3)": [30, 30, 20, 30, 20, 20],
        'A=Bank(["1.1", "2.1", "3.1"])': ["1.1", "1.1", "2.1", "3.1", "2.1", "3.1"],
        'A=Bank(["U", "V", "U"])': ["U", "U", "V", "U", "V", "U"],
    }.items():
        _, built = build_any(tmp_path, loads(items, 5))
        assert on_a(built, 5) == expected


def test_a_wire_to_a_joined_bank_uses_the_wires_of_that_bank(tmp_path: Path) -> None:
    items = "A=Bank([3], wires=2), B=Bank([4, 5], wires=3)"
    _, built = build_any(tmp_path, loads(items, 4, JOIN) + "    with power(TB.B): load(R4)\n")
    got = picks(built)
    assert (got["TB:A TB:B"], got["TB:B TB:A"]) == (3, 4)
    assert on_a(built, 3) == [3, 4, 5, 4]


TWO_BANKS = "A=Bank(2, wires=2), B=Bank(2, wires=2)"
LOADS = [f"TB:A R{i}:A1" for i in range(1, 6)]


@pytest.mark.parametrize(
    ("joins", "expected"),
    [
        # The wire from TB:1 to TB:3 joins the two banks, so R3 to R5 go on to the bank B.
        (
            "with power(TB[1]): feed(TB[3])\n",
            [("TB:A P", "1"), *zip(LOADS, ["2", "2", "3", "4", "4"], strict=True)],
        ),
        (
            "with power(TB[1]): feed(TB.B)\n",
            [
                ("TB:A P", "1"),
                *zip(LOADS[:2], ["2", "2"], strict=True),
                ("TB:B TB:1", "3"),
                *zip(LOADS[2:], ["3", "4", "4"], strict=True),
            ],
        ),
        # The wire that joins the two banks gets its terminal right after the feed.
        (
            "with power(TB.A): feed(TB[4])\n",
            [
                ("TB:A P", "1"),
                ("TB:A TB:4", "1"),
                *zip(LOADS[:3], ["2", "2", "3"], strict=True),
                ("TB:A R5:A1", "3"),
                ("TB:A R4:A1", "4"),
            ],
        ),
    ],
    ids=["terminal to terminal", "terminal to bank", "bank to terminal"],
)
def test_a_wire_that_names_a_terminal_joins_two_banks(
    tmp_path: Path, joins: str, expected: list[tuple[str, str]]
) -> None:
    _, built = build_any(tmp_path, loads(TWO_BANKS, 5, joins))
    # The row that names the other bank starts nothing there.
    assert [f.code for f in built.findings] == ["not-started"]
    assert [(key, str(number)) for key, number in picks(built).items()] == expected


@pytest.mark.parametrize("first", ["2", "10"])
def test_two_rets_to_one_bank_wire_the_terminal_that_comes_first_on_the_strip(
    tmp_path: Path, first: str
) -> None:
    # Both ret= put R1:A2 on the bank N, so one wire lands. It comes from TB:2, which stands
    # before TB:10 on the strip, though "10" sorts before "2" as text.
    other = "10" if first == "2" else "2"
    text = panel(
        f'TB = Strip("TB", N=Bank(10))\n{R1}',
        "with power(N1): feed(TB.N)\n"
        f"with power(P, ret=TB[{first}]): load(R1)\nwith power(P, ret=TB[{other}]): load(R1)",
    )
    _, built = build_any(tmp_path, text)
    assert built.findings == []
    assert [str(w.id) for w in built.wires if "R1:A2" in str(w.id)] == ["TB:2>R1:A2"]


@pytest.mark.parametrize(
    ("feeds", "points"),
    [
        # P comes to TB[1], and N1 to the whole bank.
        ("with power(P): feed(TB[1])\nwith power(N1): feed(TB.A)\n", "different points"),
        # P comes to TB[1] and N2 to TB[3], and no row names the bank whole.
        ("with power(P): feed(TB[1])\nwith power(N2): feed(TB[3])\n", "N2 and P"),
    ],
)
def test_rows_that_meet_on_a_bank_and_on_its_terminal_name_the_bank(
    tmp_path: Path, feeds: str, points: str
) -> None:
    # The message names the bank once, and none of its terminals.
    text = panel(
        f'TB = Strip("TB", A=Bank(4))\n{relays(2)}',
        f"{feeds}with power(P, ret=TB[3]): load(R1)\nwith power(P, ret=TB[2]): load(R2)",
    )
    _, built = build_any(tmp_path, text)
    (finding,) = [f for f in built.findings if f.code == "rows-joined"]
    assert finding.message == f"These lines come from {points}, and TB:A would connect them."


def test_two_combs_on_one_place(tmp_path: Path) -> None:
    items = "A=Bank(2), J=Comb(), M=Bank(1, wires={}), J2=Comb(), B=Bank(2)"
    _, built = build_any(tmp_path, loads(items.format(2), 2))
    assert built.findings == []
    path, built = build_any(tmp_path, loads(items.format(1), 2))
    finding = found(built.findings, "strip-too-small", path, 6)
    assert finding.level == "warning"
    assert finding.problem == "TB:M has no room for the combs beside it."
    assert codes(built) == [("strip-too-small", 6)]


def test_a_comb_takes_the_place_of_a_wire_on_each_terminal_beside_it(tmp_path: Path) -> None:
    # A KN-T12 terminal accepts two wires. A comb lands in the clamp of the terminal on each side
    # of it. TB:2 and TB:3 then have room for one wire each. test_pin_wires.py checks that the
    # supplied links of an RS4N-DE take no place from the wires on its screws.
    items = "A=Bank(KN_T12(2)), J=Comb(), B=Bank(KN_T12(2))"
    part = "from ferrule.hardware.automationdirect import KN_T12\n"
    _, built = build_any(tmp_path, part + loads(items, 5))
    assert built.findings == []
    assert Counter(on_a(built, 5)) == {1: 2, 2: 1, 3: 1, 4: 2}
    _, built = build_any(tmp_path, part + loads(items, 6))
    assert [f.code for f in built.findings] == ["strip-too-small"]


def test_the_wires_of_a_bank_are_not_those_of_its_separate_terminals(tmp_path: Path) -> None:
    text = panel(
        f'TB = Strip("TB", A=Bank(2, wires=1), T=Terminals(2, wires=3))\n{relays(2)}',
        "with power(P):\n    with wire(TB[3]):\n        load(R1)\n        load(R2)",
    )
    _, built = build_any(tmp_path, text)
    assert built.findings == []


# ── the lock ────────────────────────────────────────────────────────────


def locked(tmp_path: Path, **terminals: str) -> None:
    """Write a lock with the terminal of the wire to the coil of each relay in *terminals*."""
    lines = "".join(f'"TB:{mark} > {tag}:A1" = "P"\n' for tag, mark in terminals.items())
    text = f"version = 2\n\n[wires]\n{lines}"
    (tmp_path / "panel.ferrule.lock").write_text(text, encoding="utf-8")


def about_lock(built: BuiltProject) -> list[str]:
    return [f.message for f in built.findings if f.code.startswith("lock-")]


def test_the_lock_holds_the_marking(tmp_path: Path) -> None:
    assert lock_of(tmp_path, GOOD["dots"])["TB:A R5:A1"] == "3.1"
    assert '"TB:3.1 > R5:A1" = "P"\n' in (tmp_path / "panel.ferrule.lock").read_text(
        encoding="utf-8"
    )


def test_rows_in_another_order_keep_the_lock(tmp_path: Path) -> None:
    text = GOOD["repeat apart"]
    before = lock_of(tmp_path, text)
    built = again(
        tmp_path,
        text.replace("load(R1)", "load(X)")
        .replace("load(R5)", "load(R1)")
        .replace("load(X)", "load(R5)"),
    )
    assert (built.findings, picks(built)) == ([], before)
    assert not ferrule.write_lock(built)


def test_wires_with_one_marking_use_as_many_places_as_it_has(tmp_path: Path) -> None:
    # Four wires fit on the two terminals marked U, so the others go to V.
    locked(tmp_path, R1="U", R2="U", R3="U")
    _, built = build_any(tmp_path, GOOD["repeat apart"])
    assert on_a(built, 5) == ["V", "U", "U", "U", "V", "U"]
    assert not any("Take out" in message for message in about_lock(built))
    locked(tmp_path, R1="U", R2="U", R3="U", R4="U", R5="U")
    _, built = build_any(tmp_path, GOOD["repeat apart"])
    # The wire that comes last in the lock finds no room there.
    (message,) = about_lock(built)
    assert "Take out TB:U > R5:A1. Put in " in message and "TB:V > R5:A1" in message


def test_the_terminal_of_a_wire_that_is_gone_is_free(tmp_path: Path) -> None:
    locked(tmp_path, R9="3")
    _, built = build_any(tmp_path, loads("A=Bank([3, 3])", 3))
    assert {f.code for f in built.findings} == {"lock-changed"}


@pytest.mark.parametrize("value", ["1", "B"])
def test_a_marking_that_the_bank_does_not_have(tmp_path: Path, value: str) -> None:
    locked(tmp_path, R1=value)
    _, built = build_any(tmp_path, loads("A=Bank([3, 3])", 2))
    (message,) = about_lock(built)
    assert f"Take out TB:{value} > R1:A1. Put in " in message and "TB:3 > R1:A1" in message


def test_fewer_wires_than_the_lock_has(tmp_path: Path) -> None:
    lock_of(tmp_path, GOOD["wires"])
    built = again(tmp_path, GOOD["wires"].replace("wires=4", "wires=3"))
    assert built.errors == [] and "Take out TB:" in about_lock(built)[0]


def test_a_marking_keeps_its_wires_when_the_list_changes(tmp_path: Path) -> None:
    text = GOOD["dots"]
    before = lock_of(tmp_path, text)
    built = again(tmp_path, text.replace('"1.1", "2.1"', '"NEW", "2.1", "1.1"'))
    assert (built.findings, picks(built)) == ([], before)


def test_a_number_and_its_text_are_one_marking(tmp_path: Path) -> None:
    results = []
    for items in ('A=Bank(["3", 3])', 'A=Bank([3, "3"])', "A=Bank([3, 3])"):
        _, built = build_any(tmp_path, loads(items, 3))
        assert built.findings == []
        assert len({type(t.number) for t in built.terminals}) == 1
        results.append((wires(built), built.lock_wires))
    assert results[0] == results[1] == results[2]


def test_a_list_uses_up_places(tmp_path: Path) -> None:
    text = panel(
        f'TB = Strip("TB", A=Bank([30] * 3), T=Terminals(2))\n{LS1}\n{LS2}\n{relays(1)}',
        "with power(P):\n    with wire(TB[5], LS1.no, LS2.no, TB[4]): load(R1)\n"
        "    feed(TB.A)\nwith power(TB.A): feed(TB[5])",
    )
    _, built = build_any(tmp_path, text)
    # The bank holds places 1 to 3, so the separate terminals are 4 and 5.
    assert built.errors == []
    assert {("LS2:14", "TB:4"), ("TB:4", "R1:A1")} <= {(a, b) for a, b, _ in wires(built)}


# ── mistakes ────────────────────────────────────────────────────────────

NOT_A_LIST = "is not a number of terminals or a list of them"


@pytest.mark.parametrize(
    ("items", "label", "hint"),
    [
        ("A=Bank([])", f"[] {NOT_A_LIST}", "A=Bank([3, 3, 3])"),
        ("A=Bank(True)", f"True {NOT_A_LIST}", "A=Bank(6)"),
        ("A=Bank(2.0)", f"2.0 {NOT_A_LIST}", "A=Bank(6)"),
        ("A=Bank(None)", f"None {NOT_A_LIST}", "A=Bank(6)"),
        ("A=Bank('UV')", f"'UV' {NOT_A_LIST}", "A=Bank(6)"),
        ("A=Bank({1})", f"{{1}} {NOT_A_LIST}", "A=Bank(6)"),
        ("A=Bank(0)", "0 is not a number of terminals", "A=Bank(6)"),
        ("A=Bank([]), J=Comb(), B=Bank(1)", f"[] {NOT_A_LIST}", "A=Bank(6)"),
        ("A=Bank([1, None])", "None is not a marking", "a number or a string"),
        ("A=Bank([None] * 9)", "None is not a marking", "a number or a string"),
        ("A=Bank([1, True])", "True is not a marking", "a number or a string"),
        ("A=Bank([1, [2]])", "[2] is not a marking", "a number or a string"),
        ("A=Bank([' ']), J=Comb(), B=Bank(1)", "' ' is not a marking", "a number or a string"),
        ("A=Bank(['1.1', 2.1])", "2.1 is not a marking", "in quotes"),
        ("T=Terminals([2.5]), A=Bank(1)", "2.5 is not a marking", "in quotes"),
        ("A=Bank([3, 3]), B=Bank([3])", "two terminals are marked 3", "only inside one bank"),
        (
            "A=Bank([3, 3]), B=Bank(['3'])",
            "two terminals are marked 3",
            "only inside one bank",
        ),
        ("A=Bank([2]), B=Bank(1)", "two terminals are marked 2", "by place on the strip"),
        ("A=Bank([2, 2]), T=Terminals([2])", "two terminals are marked 2", "only inside one bank"),
        (
            "T=Terminals([2, 4]), A=Bank([2, 2])",
            "two terminals are marked 2",
            "only inside one bank",
        ),
        ("A=Bank([3, 3]), T=Terminals(1)", "two terminals are marked 3", "by place on the strip"),
        (
            "A=Bank(['B', 1]), B=Bank(2)",
            "a terminal and a bank are both called B",
            "give the bank B another name",
        ),
        # Only the bank B itself may have a terminal marked B.
        (
            "A=Bank(['B']), B=Bank(['C'])",
            "a terminal and a bank are both called B",
            "mark the terminal with something else",
        ),
        (
            "T=Terminals(['U/V']), A=Bank(['U_V'])",
            "U/V and U_V would both be TB.U_V",
            "change one marking",
        ),
        ("A=Bank(2, wires=0)", "0 is not a number of wires", "wires=4"),
        ("A=Bank(2, wires=True)", "True is not a number of wires", "wires=4"),
        ("A=Bank([3, 3], wires=-1)", "-1 is not a number of wires", "wires=4"),
        ("A=Bank(1, wires='4'), J=Comb(), B=Bank(1)", "'4' is not a number", "wires=4"),
    ],
)
def test_mistake_in_a_bank(tmp_path: Path, items: str, label: str, hint: str) -> None:
    # Seven wires are too many for most of these banks, and that has no second finding.
    n = 6 if "wires" in items or "is not a number of t" in label else 1
    path, built = build_any(tmp_path, loads(items, n))
    assert codes(built) == [("strip-item", 6)]
    finding = found(built.findings, "strip-item", path, 6)
    assert label in finding.frames[0].label
    assert hint in finding.hint


def test_a_row_lands_on_one_bank_when_two_banks_repeat_its_marking(tmp_path: Path) -> None:
    # TB[3] names a terminal of the bank A, the first bank with that marking. The bank B gets
    # no wire from P, so it is not fed.
    text = panel(
        f'TB = Strip("TB", A=Bank([3, 3]), B=Bank([3]))\n{relays(2)}',
        "with power(P): feed(TB[3])\nwith power(TB.A): load(R1)\nwith power(TB.B): load(R2)",
    )
    _, built = build_any(tmp_path, text)
    assert [f.code for f in built.findings] == ["strip-item", "not-fed"]
    (point,) = [p for p in built.points if p.name == "P"]
    assert sorted(map(str, point.pins)) == ["R1:A1", "TB:A"]


@pytest.mark.parametrize(
    "items",
    [
        "A=Bank([3] * 9)",
        "A=Bank(['U/V', 'U-V', 'U_V'])",
        "A=Bank(range(5, 8))",
        "A=Bank(['U/V']), B=Bank(['U-V'])",
        # The dot form of these markings is the name of a bank.
        "A=Bank(1), N_PE=Bank(['N/PE'] * 3)",
        "A=Bank(1), L_=Bank(['L+'] * 4)",
        "N_PE=Bank(2), A=Bank(['N/PE'])",
        # A marking may be the name of its own bank.
        "A=Bank(['A'] * 3)",
        "A=Bank(['A', 'B']), C=Bank(1)",
    ],
)
def test_markings_that_one_bank_may_have(tmp_path: Path, items: str) -> None:
    _, built = build_any(tmp_path, loads(items, 1))
    assert built.findings == []


# ── jumper bars ────────────────────────────────────────


def bars(built: ferrule.BuiltProject) -> dict[str, BuiltWire]:
    """Return the jumper bars of *built*, by the text of their ids."""
    return {str(wire.id): wire for wire in built.wires if wire.kind == "bar"}


def sheets(rows: list[str], items: str = "A=Bank(4)", n: int = 3) -> str:
    """Return a drawing of the strip TB of *items* and *n* relays, with a sheet for each of *rows*."""
    text = panel(f'TB = Strip("TB", {items})\n{relays(n)}', rows[0])
    for i, row in enumerate(rows[1:], start=2):
        body = "".join(f"    {line}\n" for line in row.splitlines())
        text += f'with Sheet("S{i}"):\n{body}'
    return text


def test_a_bar_joins_each_used_terminal_of_a_bank_to_the_next_with_a_spare_under_it(
    tmp_path: Path,
) -> None:
    text = sheets(
        ["with power(P): feed(TB[1])\nwith power(TB[3]): load(R1)\nwith power(TB[4]): load(R2)"],
        n=2,
    )
    _, built = build_any(tmp_path, text)
    assert built.errors == []
    # TB:2 takes no wire, so it is under the bar from TB:1 to TB:3.
    assert {(str(bar.start), str(bar.end)) for bar in bars(built).values()} == {
        ("TB:1", "TB:3"),
        ("TB:3", "TB:4"),
    }
    bar = bars(built)["TB:1>TB:3"]
    (fed,) = [w for w in built.wires if str(w.start) == "P"]
    assert (bar.number, bar.sheet, bar.point) == (None, None, fed.point)


def test_a_bar_runs_from_the_last_terminal_into_a_full_bank_itself(tmp_path: Path) -> None:
    # A bank of one terminal is full after two wires, so the third lands on TB:A itself. The
    # bank's pin stands for the terminal that the bank lacks, so the chain goes on into it.
    _, built = build_any(tmp_path, loads("A=Bank(1)", 2))
    assert "strip-too-small" in {f.code for f in built.findings}
    assert any("TB:A" in (str(w.start), str(w.end)) for w in built.wires if w.kind == "wire")
    (bar,) = bars(built).values()
    assert (str(bar.start), str(bar.end)) == ("TB:1", "TB:A")


def test_no_bar_runs_into_a_bank_that_no_wire_lands_on(tmp_path: Path) -> None:
    text = sheets(
        ["with power(P): feed(TB[1])\nwith power(TB.A): load(R1)\nwith power(TB.A): load(R2)"], n=2
    )
    _, built = build_any(tmp_path, text)
    assert built.errors == []
    assert {(str(bar.start), str(bar.end)) for bar in bars(built).values()} == {("TB:1", "TB:2")}


def test_a_bar_is_on_each_sheet_that_draws_the_terminal_it_runs_into(tmp_path: Path) -> None:
    text = sheets(
        [
            "with power(P): feed(TB[1])\nwith power(TB[2]): load(R1)",
            "with power(TB[3]): load(R2)",
            "with power(TB[3]): load(R3)",
        ]
    )
    _, built = build_any(tmp_path, text)
    assert built.errors == []
    found = {name: bar.sheets for name, bar in bars(built).items()}
    sheet_of = {s.title: s.number for s in built.sheets}
    assert found == {
        "TB:1>TB:2": (sheet_of["S"],),
        "TB:2>TB:3": (sheet_of["S2"], sheet_of["S3"]),
    }


def test_a_bar_runs_beside_a_wire_between_its_terminals(tmp_path: Path) -> None:
    # The bar is part of the bank, so a wire that a row draws between the same two terminals
    # does not stand for it. Its id tells it from the wire's.
    text = sheets(
        ["with power(P): feed(TB[1])\nwith power(TB[1]): feed(TB[2])\nwith power(TB[2]): load(R1)"],
        n=1,
    )
    _, built = build_any(tmp_path, text)
    assert built.errors == []
    assert [(str(bar.start), str(bar.end)) for bar in bars(built).values()] == [("TB:1", "TB:2")]
    assert set(bars(built)) == {"TB:1>TB:2#bar"}
    assert "TB:1>TB:2" in {str(w.id) for w in built.wires if w.kind == "wire"}


def test_the_lock_and_the_wire_list_leave_the_bars_out(tmp_path: Path) -> None:
    rows = "with power(P): feed(TB[1])\n" + "".join(
        f"with power(TB[{i + 1}]): load(R{i})\n" for i in range(1, 4)
    )
    path, built = build_any(tmp_path, sheets([rows]))
    assert built.errors == []
    assert set(bars(built)) == {"TB:1>TB:2", "TB:2>TB:3", "TB:3>TB:4"}
    ferrule.write_lock(built)
    lock = (path.parent / "panel.ferrule.lock").read_text(encoding="utf-8")
    listed = wire_list(built)
    for name, bar in bars(built).items():
        assert name not in lock
        assert f"{bar.start}>{bar.end}" not in lock
        assert (str(bar.start), str(bar.end)) not in {row[1:3] for row in listed}
        assert (str(bar.end), str(bar.start)) not in {row[1:3] for row in listed}
