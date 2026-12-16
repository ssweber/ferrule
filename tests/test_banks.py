"""Banks that say how many wires each terminal accepts, or list the markings of their terminals.

test_resolve.py builds the texts in GOOD with their rows in other orders.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_build import caret_text, codes, found
from test_ret import LS1, R1, panel
from test_strips import GOOD as STRIP_GOOD
from test_strips import LS2, MISTAKE_TEXTS, TWO_CIRCUIT_TEXTS, build_any, wires
from test_terminals import GOOD as PICK_GOOD
from test_terminals import again, lock_of, picks

import ferrule
from ferrule.built import BuiltWire
from ferrule.wirelist import wire_list


def relays(n: int) -> str:
    return "\n".join(R1.replace("R1", f"R{i}") for i in range(1, n + 1)).replace(
        ".unused", ".pin(Return, N1).unused"
    )


def loads(items: str, n: int, joins: str = "") -> str:
    """Return a drawing with the strip TB of *items* on line 6, and n + 1 wires on its bank A."""
    rows = "".join(f"    load(R{i})\n" for i in range(1, n + 1))
    return panel(
        f'TB = Strip("TB", [{items}])\n{relays(n)}',
        f"with power(P): feed(TB.A)\n{joins}with power(TB.A):\n{rows}",
    )


def on_a(built: ferrule.BuiltProject, n: int) -> list[int | str]:
    """Return the terminals of the wire from P and of the wires to the *n* relays."""
    got = picks(built)
    return [got[f"TB:A {end}"] for end in ("P", *(f"R{i}:A1" for i in range(1, n + 1)))]


JOIN = "with power(TB.A): feed(TB.B)\n"
GOOD = {
    "wires": loads('Bank("A", 2, wires=4)', 7),
    "repeat": loads('Bank("A", [3] * 4)', 7),
    "dots": loads('Bank("A", ["1.1", "2.1", "3.1"])', 5),
    "repeat apart": loads('Bank("A", ["U", "V", "U"])', 5),
    "comb": loads('Bank("A", [3, 3]), Comb(), Bank("B", [4], wires=4)', 5),
    "joined by a wire": loads('Bank("A", [3], wires=3), Bank("B", [4, 4])', 4, JOIN).replace(
        "    load(R4)", "with power(TB.B): load(R4)"
    ),
    "bare strip": panel(
        'TB = Strip("TB", [Bank("A", [30, 30], wires=3), Terminals(2)])\n' + f"{LS1}\n{relays(1)}",
        "with power(P): feed(TB.A)\nwith power(TB.A):\n    with wire(LS1, TB): load(R1)",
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
    """Return *text* with a list in each Bank("X", n), and the marking of each bank terminal.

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
            if part[1] == "Terminals(":
                return part[0]
            own = [f"{spots[0] if repeat else n}.1" for n in spots]
            marks.update(
                {f"{line[1]}:{n}": f"{line[1]}:{m}" for n, m in zip(spots, own, strict=True)}
            )
            return f"{part[1]}{own}"

        return re.sub(r'(Bank\("\w+", |Terminals\()(\d+)', item, line[0])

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
    if re.search(r'Strip\("TB".*Bank\("\w+", \d', text)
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
        ('Bank("A", 2)', 4, "2 wires"),
        ('Bank("A", 2, wires=4)', 8, "4 wires"),
        ('Bank("A", 2, wires=1)', 2, "1 wire"),
        ('Bank("A", [3, 3, 3])', 6, "2 wires"),
        ('Bank("A", [3, 3, 3], wires=3)', 9, "3 wires"),
        ('Bank("A", ["U", "V", "U"])', 6, "2 wires"),
        ('Bank("A", [1, 1, 2]), Terminals([9], wires=8)', 6, "2 wires"),
        # The comb uses one place, and the bank B has one wire for two terminals.
        ('Bank("A", [3, 3]), Comb(), Bank("B", [4, 4], wires=1)', 4, "2 wires"),
        ('Bank("A", [3, 3], wires=1), Comb(), Bank("B", [4, 4], wires=4)', 8, "1 wire"),
    ],
)
def test_terminals_times_wires_fit(tmp_path: Path, items: str, room: int, each: str) -> None:
    _, built = build_any(tmp_path, loads(items, room - 1))
    assert built.findings == []
    path, built = build_any(tmp_path, loads(items, room))
    finding = found(built.findings, "strip-too-small", path, path.read_text().count("\n"))
    assert (finding.level, finding.problem) == ("warning", "TB:A has no room for 1 wire.")
    assert f"each of its terminals accepts {each}" in finding.hint
    assert codes(built) == [("strip-too-small", finding.where.line)]
    assert ("TB:A", f"R{room}:A1") in {(a, b) for a, b, _ in wires(built)}


def test_the_build_fills_one_terminal_at_a_time(tmp_path: Path) -> None:
    for items, expected in {
        'Bank("A", 2, wires=3)': [1, 1, 1, 2, 2, 2],
        'Bank("A", [30, 20], wires=3)': [30, 30, 30, 20, 20, 20],
        'Bank("A", ["1.1", "2.1", "3.1"])': ["1.1", "1.1", "2.1", "2.1", "3.1", "3.1"],
        'Bank("A", ["U", "V", "U"])': ["U", "U", "V", "V", "U", "U"],
    }.items():
        _, built = build_any(tmp_path, loads(items, 5))
        assert on_a(built, 5) == expected


def test_a_wire_to_a_joined_bank_uses_the_wires_of_that_bank(tmp_path: Path) -> None:
    items = 'Bank("A", [3], wires=2), Bank("B", [4, 5], wires=3)'
    _, built = build_any(tmp_path, loads(items, 4, JOIN) + "    with power(TB.B): load(R4)\n")
    got = picks(built)
    assert (got["TB:A TB:B"], got["TB:B TB:A"]) == (3, 4)
    assert on_a(built, 3) == [3, 4, 4, 5]


def test_two_combs_on_one_place(tmp_path: Path) -> None:
    items = 'Bank("A", 2), Comb(), Bank("M", 1, wires={}), Comb(), Bank("B", 2)'
    _, built = build_any(tmp_path, loads(items.format(2), 2))
    assert built.findings == []
    path, built = build_any(tmp_path, loads(items.format(1), 2))
    finding = found(built.findings, "strip-too-small", path, 6)
    assert finding.level == "warning"
    assert finding.problem == "TB:M has no room for the combs beside it."
    assert codes(built) == [("strip-too-small", 6)]


def test_the_wires_of_a_bank_are_not_those_of_a_bare_strip(tmp_path: Path) -> None:
    text = panel(
        f'TB = Strip("TB", [Bank("A", 2, wires=1), Terminals(2, wires=3)])\n{relays(2)}',
        "with power(P):\n    with wire(TB):\n        load(R1)\n        load(R2)",
    )
    _, built = build_any(tmp_path, text)
    assert built.findings == []


# ── the lock ────────────────────────────────────────────────────────────


def locked(tmp_path: Path, *entries: str) -> Path:
    path = tmp_path / "ferrule.lock"
    lines = [f'"TB:A {entry}' for entry in entries]
    path.write_text("\n".join(["[terminals]", *lines, ""]), encoding="utf-8")
    return path


def test_the_lock_holds_the_marking(tmp_path: Path) -> None:
    assert lock_of(tmp_path, GOOD["dots"])["TB:A R5:A1"] == "3.1"
    assert '"TB:A R5:A1" = "3.1"\n' in (tmp_path / "ferrule.lock").read_text(encoding="utf-8")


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


def test_entries_with_one_marking_use_as_many_places_as_it_has(tmp_path: Path) -> None:
    # Four wires fit on the two terminals marked U, so the others go to V.
    entries = [f'R{i}:A1" = "U"' for i in (1, 2, 3)]
    locked(tmp_path, *entries)
    _, built = build_any(tmp_path, GOOD["repeat apart"])
    assert built.findings == []
    assert on_a(built, 5) == ["V", "U", "U", "U", "V", "U"]
    lock = locked(tmp_path, *entries, 'R4:A1" = "U"', 'R5:A1" = "U"')
    _, built = build_any(tmp_path, GOOD["repeat apart"])
    (error,) = built.errors
    assert (error.code, caret_text(error)) == ("lock-terminal", "TB:A R5:A1")
    assert error.hint.startswith("write a marking of the bank that still has room")
    assert error.where.line == 6
    assert error.where.file == str(lock)


def test_an_entry_that_matches_nothing_uses_a_place(tmp_path: Path) -> None:
    locked(tmp_path, 'R9:A1" = "3"')
    _, built = build_any(tmp_path, loads('Bank("A", [3, 3])', 3))
    assert sorted(f.code for f in built.findings) == ["lock-stale", "strip-too-small"]


@pytest.mark.parametrize("value", ["1", "B"])
def test_a_marking_that_the_bank_does_not_have(tmp_path: Path, value: str) -> None:
    locked(tmp_path, f'R1:A1" = "{value}"')
    _, built = build_any(tmp_path, loads('Bank("A", [3, 3])', 2))
    assert [f.code for f in built.errors] == ["lock-terminal"]


def test_fewer_wires_than_the_lock_has(tmp_path: Path) -> None:
    lock_of(tmp_path, GOOD["wires"])
    built = again(tmp_path, GOOD["wires"].replace("wires=4", "wires=3"))
    assert {f.code for f in built.errors} == {"lock-terminal"}


def test_a_marking_keeps_its_wires_when_the_list_changes(tmp_path: Path) -> None:
    text = GOOD["dots"]
    before = lock_of(tmp_path, text)
    built = again(tmp_path, text.replace('"1.1", "2.1"', '"NEW", "2.1", "1.1"'))
    assert (built.findings, picks(built)) == ([], before)


def test_a_number_and_its_text_are_one_marking(tmp_path: Path) -> None:
    results = []
    for items in ('Bank("A", ["3", 3])', 'Bank("A", [3, "3"])', 'Bank("A", [3, 3])'):
        _, built = build_any(tmp_path, loads(items, 3))
        assert built.findings == []
        assert len({type(t.number) for t in built.terminals}) == 1
        results.append((wires(built), ferrule.new_terminals(built)))
    assert results[0] == results[1] == results[2]


def test_a_list_uses_up_places(tmp_path: Path) -> None:
    text = panel(
        f'TB = Strip("TB", [Bank("A", [30] * 3), Terminals(2)])\n{LS1}\n{LS2}\n{relays(1)}',
        "with power(P):\n    with wire(TB[5], LS1, LS2, TB): load(R1)\n"
        "    feed(TB.A)\nwith power(TB.A): feed(TB[5])",
    )
    _, built = build_any(tmp_path, text)
    assert picks(built)["TB LS2:14 R1:A1"] == 4


# ── mistakes ────────────────────────────────────────────────────────────

NOT_A_LIST = "is not a number of terminals or a list of them"


@pytest.mark.parametrize(
    ("items", "label", "hint"),
    [
        ("Bank('A', [])", f"[] {NOT_A_LIST}", 'Bank("P", [3, 3, 3])'),
        ("Bank('A', True)", f"True {NOT_A_LIST}", 'Bank("P", 6)'),
        ("Bank('A', 2.0)", f"2.0 {NOT_A_LIST}", 'Bank("P", 6)'),
        ("Bank('A', None)", f"None {NOT_A_LIST}", 'Bank("P", 6)'),
        ("Bank('A', 'UV')", f"'UV' {NOT_A_LIST}", 'Bank("P", 6)'),
        ("Bank('A', {1})", f"{{1}} {NOT_A_LIST}", 'Bank("P", 6)'),
        ("Bank('A', 0)", "0 is not a number of terminals", 'Bank("P", 6)'),
        ("Bank('A', []), Comb(), Bank('B', 1)", f"[] {NOT_A_LIST}", 'Bank("P", 6)'),
        ("Bank('A', [1, None])", "None is not a marking", "a number or a string"),
        ("Bank('A', [None] * 9)", "None is not a marking", "a number or a string"),
        ("Bank('A', [1, True])", "True is not a marking", "a number or a string"),
        ("Bank('A', [1, [2]])", "[2] is not a marking", "a number or a string"),
        ("Bank('A', [' ']), Comb(), Bank('B', 1)", "' ' is not a marking", "a number or a string"),
        ("Bank('A', ['1.1', 2.1])", "2.1 is not a marking", "in quotes"),
        ("Terminals([2.5]), Bank('A', 1)", "2.5 is not a marking", "in quotes"),
        ("Bank('A', [3, 3]), Bank('B', [3])", "two terminals are marked 3", "only inside one bank"),
        (
            "Bank('A', [3, 3]), Bank('B', ['3'])",
            "two terminals are marked 3",
            "only inside one bank",
        ),
        ("Bank('A', [2]), Bank('B', 1)", "two terminals are marked 2", "by place on the strip"),
        ("Bank('A', [2, 2]), Terminals([2])", "two terminals are marked 2", "only inside one bank"),
        (
            "Terminals([2, 4]), Bank('A', [2, 2])",
            "two terminals are marked 2",
            "only inside one bank",
        ),
        ("Bank('A', [3, 3]), Terminals(1)", "two terminals are marked 3", "by place on the strip"),
        (
            "Bank('A', ['B', 1]), Bank('B', 2)",
            "a terminal and a bank are both called B",
            "give the bank B another name",
        ),
        # Only the bank B itself may have a terminal marked B.
        (
            "Bank('A', ['B']), Bank('B', ['C'])",
            "a terminal and a bank are both called B",
            "mark the terminal with something else",
        ),
        (
            "Terminals(['U/V']), Bank('A', ['U_V'])",
            "U/V and U_V would both be TB.U_V",
            "change one marking",
        ),
        ("Bank('A', 2, wires=0)", "0 is not a number of wires", "wires=4"),
        ("Bank('A', 2, wires=True)", "True is not a number of wires", "wires=4"),
        ("Bank('A', [3, 3], wires=None)", "None is not a number of wires", "wires=4"),
        ("Bank('A', 1, wires='4'), Comb(), Bank('B', 1)", "'4' is not a number", "wires=4"),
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


@pytest.mark.parametrize(
    "items",
    [
        "Bank('A', [3] * 9)",
        "Bank('A', ['U/V', 'U-V', 'U_V'])",
        "Bank('A', range(5, 8))",
        "Bank('A', ['U/V']), Bank('B', ['U-V'])",
        # The dot form of these markings is the name of a bank.
        "Bank('A', 1), Bank('N_PE', ['N/PE'] * 3)",
        "Bank('A', 1), Bank('L_', ['L+'] * 4)",
        "Bank('N_PE', 2), Bank('A', ['N/PE'])",
        # A marking may be the name of its own bank (decisions #107).
        "Bank('A', ['A'] * 3)",
        "Bank('A', ['A', 'B']), Bank('C', 1)",
    ],
)
def test_markings_that_one_bank_may_have(tmp_path: Path, items: str) -> None:
    _, built = build_any(tmp_path, loads(items, 1))
    assert built.findings == []


# ── jumper bars (decisions #198) ────────────────────────────────────────


def bars(built: ferrule.BuiltProject) -> dict[str, BuiltWire]:
    """Return the jumper bars of *built*, by the text of their ids."""
    return {str(wire.id): wire for wire in built.wires if wire.kind == "bar"}


def sheets(rows: list[str], items: str = 'Bank("A", 4)', n: int = 3) -> str:
    """Return a drawing of the strip TB of *items* and *n* relays, with a sheet for each of *rows*."""
    text = panel(f'TB = Strip("TB", [{items}])\n{relays(n)}', rows[0])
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
    _, built = build_any(tmp_path, loads('Bank("A", 1)', 2))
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
    lock = (path.parent / "ferrule.lock").read_text(encoding="utf-8")
    listed = wire_list(built)
    for name, bar in bars(built).items():
        assert name not in lock
        assert f"{bar.start}>{bar.end}" not in lock
        assert (str(bar.start), str(bar.end)) not in {row[1:3] for row in listed}
        assert (str(bar.end), str(bar.start)) not in {row[1:3] for row in listed}
