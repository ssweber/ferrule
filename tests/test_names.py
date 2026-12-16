"""Terminals with the markings on the drawing: `Terminals([12, 30, 31, "GND"])`.

The drawings with counted terminals in test_strips.py and test_terminals.py
are built again with a list. Only the markings may differ. The markings sort
like the numbers, because the marking decides where two terminals tie.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_build import caret_text, codes, found
from test_paths_meet import MEET_TEXTS
from test_resolve import both_orders, shuffled
from test_ret import LS1, R1, panel
from test_strips import GOOD as STRIP_GOOD
from test_strips import (
    LS2,
    MISTAKE_TEXTS,
    OR_END,
    OR_MEET,
    R1N,
    R2N,
    TWO_CIRCUIT_TEXTS,
    build_any,
    wires,
)
from test_terminals import GOOD as PICK_GOOD
from test_terminals import again, lock_of, picks

import ferrule
from ferrule.findings import RecordError
from ferrule.wirelist import wire_list

LISTED = 'TB = Strip("TB", [Terminals([12, 30, 31, "GND"])])'


def one(items: str, row: str = "with power(P): load(R1)") -> str:
    """Return a drawing with the strip TB of *items* on line 8, and R1 in *row*."""
    return panel(f'{LS1 if "LS1" in row else ""}\n{R1N}\nTB = Strip("TB", [{items}])', row)


# ── a listed terminal against a counted one ─────────────────────────────


def as_list(text: str, named: bool) -> tuple[str, dict[str, str]]:
    """Return *text* with a list in each Terminals(n), and the marking of each listed terminal.

    Terminal 2 is marked T/2 if *named* is true, and 92 if not.
    """
    marks: dict[str, str] = {}

    def strip(found: re.Match[str]) -> str:
        place = 1

        def item(part: re.Match[str]) -> str:
            nonlocal place
            kind, size = part[1], int(part[2])
            spots = range(place, place + size)
            place += size
            if kind.startswith("Bank"):
                return part[0]
            listed = [f"T/{n}" if named else int(f"9{n}") for n in spots]
            marks.update(
                {f"{found[1]}:{n}": f"{found[1]}:{m}" for n, m in zip(spots, listed, strict=True)}
            )
            return f"{kind}{listed}"

        return re.sub(r'(Bank\("\w+", |Terminals\()(\d+)', item, found[0])

    text = re.sub(r'Strip\("(\w+)".*', strip, text)

    def number(tag: str, n: str) -> str:
        mark = marks.get(f"{tag}:{n}", f"{tag}:{n}").split(":")[1]
        return f".T_{n}" if mark.startswith("T/") else f"[{mark}]"

    tags = "|".join({key.split(":")[0] for key in marks})
    return re.sub(rf"\b({tags})\[(\d+)\]", lambda m: m[1] + number(m[1], m[2]), text), marks


TWINS = {
    name: text
    for name, text in {
        **{f"strip, {n}": t for n, t in STRIP_GOOD.items()},
        **{f"pick, {n}": t for n, t in PICK_GOOD.items() if n != "three strips"},
        **{f"mistake, {n}": t for n, t in MISTAKE_TEXTS.items()},
        **{f"two circuits, {n}": t for n, t in TWO_CIRCUIT_TEXTS.items()},
        **{f"or, {n}": t for n, t in OR_MEET.items()},
        "or, the end of the Or": OR_END,
        **{f"meet, {n}": t for n, t in MEET_TEXTS.items()},
    }.items()
    # One strip has a device tag, so its tag is not the name that the rows use.
    if isinstance(text, str) and "Terminals(" in text and name != "mistake, tag of a device"
}


@pytest.mark.parametrize("named", [True, False], ids=["names", "numbers"])
@pytest.mark.parametrize("name", TWINS)
def test_a_listed_terminal_is_a_counted_one_with_a_marking(
    tmp_path: Path, name: str, named: bool
) -> None:
    text, marks = as_list(TWINS[name], named)
    assert marks
    _, counted = build_any(tmp_path, TWINS[name])
    _, listed = build_any(tmp_path, text)

    def end(node: str) -> str:
        return marks.get(node, node)

    assert wires(listed) == {(end(a), end(b), number) for a, b, number in wires(counted)}
    assert sorted((f.code, f.level) for f in listed.findings) == sorted(
        (f.code, f.level) for f in counted.findings
    )
    assert len(listed.points) == len(counted.points)
    assert {end(f"{t.strip}:{t.number}") for t in counted.terminals} == {
        f"{t.strip}:{t.number}" for t in listed.terminals
    }


def test_the_drawings_compared_include_each_file() -> None:
    assert {name.split(",")[0] for name in TWINS} == {
        "strip",
        "pick",
        "mistake",
        "two circuits",
        "or",
        "meet",
    }
    assert len(TWINS) > 60


def test_a_list_of_the_places_is_the_count(tmp_path: Path) -> None:
    row = "with power(P):\n    with wire(LS1, TB[9]): load(R1)"
    hints = []
    for items in ('Bank("P", 2), Terminals(4)', 'Bank("P", 2), Terminals([3, 4, 5, 6])'):
        with pytest.raises(RecordError) as caught:
            build_any(tmp_path, one(items, row))
        hints.append(caught.value.finding.hint)
    assert hints == ["name one terminal or bank: TB.P, TB[3] to TB[6]"] * 2


# ── the marking in rows, the wire list, the messages and the lock ───────


def test_rows_name_the_marking(tmp_path: Path) -> None:
    text = one(
        'Terminals([12, "GND", "BU/WH", "24V", "location", 31])',
        "with power(P):\n"
        '    with wire(TB[12], TB.GND, TB.BU_WH, TB["24V"], LS1, TB["location"]): load(R1)\n',
    )
    _, built = build_any(tmp_path, text)
    assert built.findings == []
    ends = [(a, b) for _, a, b, *_ in wire_list(built)]
    assert ends[:6] == [
        ("P", "TB:12"),
        ("TB:12", "TB:GND"),
        ("TB:GND", "TB:BU/WH"),
        ("TB:BU/WH", "TB:24V"),
        ("TB:24V", "LS1:13"),
        ("LS1:14", "TB:location"),
    ]


def test_several_terminals_in_one_item(tmp_path: Path) -> None:
    results = []
    for item in ("(TB[12], TB[30], TB.GND)", "(TB[12], TB[30], LAST)"):
        rows = f"with power(P, N1, N2): feed({item})\n"
        rows += "with power(TB[12]): load(R1)\n"
        rows += "with power(TB[30]): load(R2)\nwith power(TB.GND): load(R3)"
        devices = LISTED + "\nLAST = TB.GND\n"
        devices += "\n".join(R1N.replace("R1", f"R{n}") for n in (1, 2, 3))
        _, built = build_any(tmp_path, panel(devices, rows))
        results.append(wires(built))
    assert results[0] == results[1]
    assert {("P", "TB:12", "P"), ("N1", "TB:30", "N1"), ("N2", "TB:GND", "N2")} <= results[0]
    _, built = build_any(
        tmp_path,
        panel(
            f"{LISTED}\n{R1N}",
            "with power(P, N1, N2): feed(TB[12, 30, 31])\nwith power(P): load(R1)",
        ),
    )
    assert {f.code for f in built.findings} == {"not-started"}


def test_a_message_prints_the_marking(tmp_path: Path) -> None:
    rows = "with power(P): feed(TB.GND)\nwith power(N1): feed(TB.GND)\nwith power(TB.GND): load(R1)"
    _, built = build_any(tmp_path, panel(f"{LISTED}\n{R1N}", rows))
    (finding,) = [f for f in built.findings if f.code == "rows-joined"]
    assert "TB:GND would connect them" in finding.problem


@pytest.mark.parametrize(
    "items",
    ['Terminals(["A:1", 2])', 'Bank("P", ["A:1", "A:1"])'],
    ids=["a separate terminal", "a bank that repeats the marking"],
)
def test_a_marking_with_a_colon_is_one_warning(tmp_path: Path, items: str) -> None:
    # The wire list and the lock print the terminal as TB:A:1, like the pin 1 of TB:A.
    _, built = build_any(tmp_path, one(items))
    (warned,) = [f for f in built.findings if f.code == "name-colon"]
    assert (warned.level, warned.where.line, caret_text(warned)) == ("warning", 8, '"A:1"')
    assert warned.frames[0].label == "the lock and the wire list print this terminal as TB:A:1"
    assert warned.hint == (
        'mark the terminal without a colon, such as "A1". TB:A:1 reads like the pin 1 of TB:A'
    )


TWO_PICKS = panel(
    f"{LISTED}\n{LS1}\n{LS2}\n{R1N}\n{R2N}",
    "with power(P):\n    with wire(LS1, TB): load(R1)\n    with wire(TB[30], LS2, TB): load(R2)",
)


def test_the_build_picks_in_the_order_of_the_list(tmp_path: Path) -> None:
    assert lock_of(tmp_path, TWO_PICKS) == {"TB LS1:14 R1:A1": 12, "TB LS2:14 R2:A1": 31}
    (tmp_path / "ferrule.lock").unlink()
    text = TWO_PICKS.replace("[12, 30, 31, ", '["Z", 30, ').replace('"GND"', '"A"')
    assert lock_of(tmp_path, text) == {"TB LS1:14 R1:A1": "Z", "TB LS2:14 R2:A1": "A"}


def test_the_lock_holds_the_marking(tmp_path: Path) -> None:
    text = TWO_PICKS.replace("12, 30, 31", "30")
    text = text.replace('"GND"', '"GND", "24V"')
    _, built = build_any(tmp_path, text)
    assert ferrule.write_lock(built)
    lock = tmp_path / "ferrule.lock"
    written = lock.read_text(encoding="utf-8")
    assert '"TB LS1:14 R1:A1" = "GND"\n' in written
    assert '"TB LS2:14 R2:A1" = "24V"\n' in written
    second = again(tmp_path, text)
    assert second.findings == []
    assert wires(second) == wires(built)
    assert {t.origin for t in second.terminals} == {"lock"}
    assert not ferrule.write_lock(second)
    # A redline in the lock moves the wires. A name that the strip lacks is an error.
    lock.write_text(written.replace('= "GND"', '= "SPARE"'), encoding="utf-8")
    moved = again(tmp_path, text.replace('"24V"', '"24V", "SPARE"'))
    assert moved.findings == []
    assert picks(moved)["TB LS1:14 R1:A1"] == "SPARE"
    broken = again(tmp_path, text)
    assert [f.code for f in broken.errors] == ["lock-terminal"]
    assert broken.errors[0].frames[0].label == "the build cannot use terminal SPARE"


def test_a_locked_marking_does_not_follow_its_place(tmp_path: Path) -> None:
    locked = lock_of(tmp_path, TWO_PICKS)
    built = again(tmp_path, TWO_PICKS.replace('[12, 30, 31, "GND"]', '["NEW", 31, "GND", 30, 12]'))
    assert (built.findings, picks(built)) == ([], locked)


def test_the_wire_limit_of_a_list(tmp_path: Path) -> None:
    rows = "with power(P):\n    with wire(LS1, TB.GND):\n        load(R1)\n        load(R2)"
    devices = f"{LISTED}\n{LS1}\n{R1N}\n{R2N}"
    path, built = build_any(tmp_path, panel(devices, rows))
    finding = found(built.findings, "terminal-full", path, 12)
    assert "TB:GND has 3 wires" in finding.problem
    _, built = build_any(tmp_path, panel(devices.replace('"GND"]', '"GND"], wires=3'), rows))
    assert built.findings == []


ORDER = {
    "picks": TWO_PICKS,
    "or": panel(
        'TB = Strip("TB", [Terminals(["Z", "B/1", 7, "A"], wires=3), Bank("P", 2), Terminals(2)])\n'
        f"{LS1}\n{LS2}\n{R1N}",
        "with power(P): feed(TB.P)\nwith power(TB.P):\n"
        "    with wire(Or(And(LS1, TB.Z), And(LS2, TB.A)), TB[7], TB): load(R1)",
    ),
    "two circuits": panel(
        f"{LISTED}\n{R1N}",
        "with power(P): feed(TB.GND)\nwith power(N1): feed(TB.GND)\nwith power(TB.GND): load(R1)",
    ),
}


@pytest.mark.parametrize("name", ORDER)
def test_the_order_of_the_rows_changes_nothing(tmp_path: Path, name: str) -> None:
    for seed in range(4):
        forward, mixed = shuffled(tmp_path, ORDER[name], seed)
        assert forward == mixed
    forward, backward = both_orders(tmp_path, ORDER[name])
    assert forward == backward


TIE = panel(
    f'TB = Strip("TB", [Terminals([10, 11, 12, 13, 14, 15, 16, "A", "B"], wires=3)])\n'
    f"{LS1}\n{LS2}\n{R1N}",
    "with power(P):\n    with wire(Or(And(LS1, TB.A), And(LS2, TB.B))): load(R1)",
)


@pytest.mark.parametrize(
    ("old", "new"), [("[10", '["NEW", 10'), ('"A", "B"', '"B", "A"')], ids=["insert", "swap"]
)
def test_a_wire_stays_on_its_marking_when_the_list_changes(
    tmp_path: Path, old: str, new: str
) -> None:
    assert old in TIE
    _, before = build_any(tmp_path, TIE)
    assert before.findings == []
    assert ("TB:A", "R1:A1") in {(a, b) for a, b, _ in wires(before)}
    ferrule.write_lock(before)
    after = again(tmp_path, TIE.replace(old, new))
    assert (after.findings, wires(after)) == ([], wires(before))
    (tmp_path / "ferrule.lock").unlink()
    _, fresh = build_any(tmp_path, TIE.replace(old, new))
    assert (fresh.findings, wires(fresh)) == ([], wires(before))


def test_a_range_of_markings(tmp_path: Path) -> None:
    devices = f'TB = Strip("TB", [Terminals(range(101, 121))])\n{LS1}\n{R1N}'
    rows = "with power(P):\n    with wire(TB[120], LS1, TB): load(R1)"
    _, built = build_any(tmp_path, panel(devices, rows))
    assert built.findings == []
    assert picks(built) == {"TB LS1:14 R1:A1": 101}
    assert ("P", "TB:120") in {(a, b) for a, b, _ in wires(built)}


# ── the numbers of counted terminals beside a list ──────────────────────


def test_counted_terminals_are_numbered_by_place(tmp_path: Path) -> None:
    # The list has places 3 and 4, so the next bank starts at 5.
    items = 'Bank("P", 2), Terminals([12, "GND"]), Bank("N", 2), Terminals(2)'
    rows = "with power(P): feed(TB.N)\nwith power(TB.N):\n    with wire(TB[7], LS1, TB): load(R1)\n"
    _, built = build_any(tmp_path, one(items, rows))
    assert built.findings == []
    assert picks(built) == {"TB LS1:14 R1:A1": 12, "TB:N P": 5, "TB:N TB:7": 5}


@pytest.mark.parametrize(
    ("items", "label"),
    [
        ("Terminals([12, 12])", "two terminals are marked 12"),
        ("Terminals([1, '1'])", "two terminals are marked 1"),
        ("Terminals(['GND']), Terminals(['GND'])", "two terminals are marked GND"),
        ("Terminals([2]), Terminals(1)", "two terminals are marked 2"),
        ("Terminals(1), Terminals([1])", "two terminals are marked 1"),
        ("Terminals([2]), Bank('P', 1)", "two terminals are marked 2"),
        ("Bank('P', 2), Terminals([2])", "two terminals are marked 2"),
        ("Bank('P', 2), Terminals(['2'])", "two terminals are marked 2"),
        ("Bank('P', 2), Terminals(['P'])", "two terminals are marked P"),
        ("Terminals(['P']), Bank('P', 2)", "two terminals are marked P"),
        ("Terminals(['A/B', 'A-B'])", "A/B and A-B would both be TB.A_B"),
        ("Terminals(['A/B']), Bank('A_B', 2)", "A/B and A_B would both be TB.A_B"),
        ("Bank('A_B', 2), Terminals(['A/B'])", "A_B and A/B would both be TB.A_B"),
        ("Terminals([1, None])", "None is not a marking"),
        ("Terminals([1, True])", "True is not a marking"),
        ("Terminals([' '])", "' ' is not a marking"),
        ("Terminals([])", "[] is not a number of terminals or a list of them"),
        ("Terminals('GND')", "'GND' is not a number of terminals or a list of them"),
    ],
)
def test_mistake_in_a_list(tmp_path: Path, items: str, label: str) -> None:
    path, built = build_any(tmp_path, one(items))
    assert codes(built) == [("strip-item", 8)]
    assert found(built.findings, "strip-item", path, 8).frames[0].label == label


def test_the_hint_for_a_number_taken_twice_says_how_numbers_are_counted(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, one("Terminals([3, 4]), Terminals(2)"))
    hints = [f.hint for f in built.findings if f.code == "strip-item"]
    assert len(hints) == 2
    assert "numbered by place on the strip" in hints[0]


def test_the_hint_for_a_marking_twice_in_one_list(tmp_path: Path) -> None:
    path, built = build_any(tmp_path, one('Terminals(["GND", "GND"])'))
    assert found(built.findings, "strip-item", path, 8).hint == "remove one of them"


# ── a name that the strip does not have ─────────────────────────────────


@pytest.mark.parametrize(
    ("item", "label", "hint"),
    [
        ('TB["GND"]', "TB has no TB['GND']", "write TB.GND"),
        ('TB["12"]', "TB has no TB['12']", "write TB[12]"),
        ('TB[12, "GND"]', "TB has no TB[12, 'GND']", "write (TB[12], TB.GND)"),
        ("TB[[12, 30]]", "names several terminals in one item", "write TB[12, 30]"),
        (
            "TB[1]",
            "TB has no TB[1]",
            'name one terminal or bank: TB.P, TB[12], TB[30], TB.GND, TB["24V"], TB[7]',
        ),
        ("TB.gnd", "TB has no TB.gnd", "TB[30], TB.GND"),
        ("TB['5']", "TB has no TB['5']", "write TB[5]"),
    ],
)
def test_unknown_name_stops_the_run(tmp_path: Path, item: str, label: str, hint: str) -> None:
    items = 'Terminals([12, 30, "GND", "24V"]), Bank("P", 2), Terminals(1)'
    with pytest.raises(RecordError) as caught:
        build_any(tmp_path, one(items, f"with power(P): feed({item})"))
    assert caught.value.finding.frames[0].label == label
    assert hint in caught.value.finding.hint


def test_a_bare_strip_hint_lists_the_names(tmp_path: Path) -> None:
    path, built = build_any(
        tmp_path,
        panel(f"{LISTED}\n{R1}.pin(Return, TB.GND)", "with power(P):\n    feed(TB)\n    load(R1)"),
    )
    finding = found(built.findings, "bare-strip", path, 10)
    assert caret_text(finding) == "TB"
    assert finding.hint == "name one terminal or bank: TB[12], TB[30], TB[31], TB.GND"
