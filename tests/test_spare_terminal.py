"""A terminal that `.unused()` marks, because one of its sides is empty on purpose.

`TB.unused(2, "6.3")` marks a separate terminal and one terminal of a bank.
A row may start from a marked terminal with no feed, or end on one that no
row starts from. test_resolve.py builds the texts in GOOD and WIRED with
their rows in other orders.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest
from test_build import caret_text, found
from test_ret import LS1, R2, panel
from test_strips import LS2, R1N, R2N, build_any
from test_terminals import picks

import ferrule
from ferrule.findings import RecordError
from ferrule.wirelist import wire_list

STRIP = 'TB = Strip("TB", [Terminals(4), Bank("N", ["6.1", "6.2", "6.3"])])'
NAMED = 'TB = Strip("TB", [Terminals(["SP1", 7]), Bank("N", 2)])'


def spare(marks: str, rows: str, devices: str = R1N, strip: str = STRIP) -> str:
    """Return a drawing whose strip has `.unused(marks)`, with *devices* and the sheet *rows*.

    With no *marks*, the strip has no `.unused()`. Line 6 holds the strip,
    and the devices follow it. With one device, the rows start on line 9.
    """
    mark = f".unused({marks})" if marks else ""
    return panel(f"{strip}{mark}\n{devices}", rows)


SWITCHED = f"{R1N}\n{LS1}"
# The rows of each drawing, its devices, the markings that make it good, and the finding
# without them.
CASES = {
    "start": ("2", "with power(TB[2]): load(R1)", R1N, "not-fed"),
    "start, through a switch": (
        "2",
        "with power(TB[2]):\n    with wire(LS1): load(R1)",
        SWITCHED,
        "not-fed",
    ),
    "end": ("2", "with power(P):\n    with wire(LS1): feed(TB[2])", LS1, "not-started"),
    "start, bank": ('"6.3"', 'with power(TB["6.3"]): load(R1)', R1N, "not-fed"),
    "end, bank": (
        '"6.3"',
        'with power(P):\n    with wire(LS1): feed(TB["6.3"])',
        LS1,
        "not-started",
    ),
    "start, then a terminal": (
        "2",
        "with power(TB[2]): feed(TB[3])\nwith power(TB[3]): load(R1)",
        R1N,
        "not-fed",
    ),
    "end, then a start from another": (
        "2, 3",
        "with power(P):\n    with wire(LS1): feed(TB[2])\nwith power(TB[3]): load(R1)",
        SWITCHED,
        ["not-fed", "not-started"],
    ),
}
GOOD = {name: spare(marks, rows, devices) for name, (marks, rows, devices, _) in CASES.items()}
GOOD["string marking"] = spare('"SP1"', "with power(TB.SP1): load(R1)", strip=NAMED)
GOOD["number beside a string"] = spare(
    "7", "with power(P):\n    with wire(LS1): feed(TB[7])", LS1, NAMED
)
GOOD["counted bank"] = spare("4", "with power(TB[4]): load(R1)", strip=NAMED)
GOOD["bare strip"] = spare("1, 2", "with power(P):\n    with wire(LS1, TB): load(R1)", SWITCHED)
GOOD["bank"] = spare(
    '"6.1"',
    "with power(P): feed(TB.N)\nwith power(TB.N):\n    load(R1)\n    load(R2)",
    f"{R1N}\n{R2N}",
)
# The drawing in design.md §2: a spare input on TB:5, and a dry contact from TB:6 to TB:7.
DRY_ROWS = "with power(TB[5]): load(R1)\nwith power(TB[6]):\n    with wire(LS1): feed(TB[7])"
GOOD["spare input and dry contact"] = spare(
    "5, 6, 7", DRY_ROWS, SWITCHED, 'TB = Strip("TB", [Terminals(8)])'
)


@pytest.mark.parametrize("text", GOOD.values(), ids=GOOD)
def test_a_marked_terminal_has_no_finding(tmp_path: Path, text: str) -> None:
    _, built = build_any(tmp_path, text)
    assert built.findings == []


@pytest.mark.parametrize(("marks", "rows", "devices", "codes"), CASES.values(), ids=CASES)
def test_without_the_mark_the_finding_stays(
    tmp_path: Path, marks: str, rows: str, devices: str, codes: str | list[str]
) -> None:
    _, built = build_any(tmp_path, spare("", rows, devices))
    expected = codes if isinstance(codes, list) else [codes]
    assert sorted(f.code for f in built.findings) == expected


@pytest.mark.parametrize(("marks", "rows", "devices", "codes"), CASES.values(), ids=CASES)
def test_the_mark_changes_no_wire(
    tmp_path: Path, marks: str, rows: str, devices: str, codes: str | list[str]
) -> None:
    _, marked = build_any(tmp_path, spare(marks, rows, devices))
    _, plain = build_any(tmp_path, spare("", rows, devices))
    assert wire_list(marked) == wire_list(plain)
    assert wire_list(marked)


def test_without_the_marks_the_dry_contact_has_findings(tmp_path: Path) -> None:
    text = GOOD["spare input and dry contact"].replace(".unused(5, 6, 7)", "", 1)
    path, built = build_any(tmp_path, text)
    assert sorted(f.code for f in built.findings) == ["not-fed", "not-fed", "not-started"]
    assert found(built.findings, "not-started", path, 12).frames[0].label == (
        "nothing starts from TB[7]"
    )
    fed = [f for f in built.findings if f.code == "not-fed"]
    assert sorted(f.frames[0].where.line for f in fed) == [10, 11]


def test_the_wire_from_a_spare_terminal_is_in_the_wire_list(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, GOOD["start, bank"])
    assert ("1", "TB:6.3", "R1:A1", "2", "panel.py:9") in wire_list(built)


@pytest.mark.parametrize("text", GOOD.values(), ids=GOOD)
def test_the_mark_may_come_after_the_rows(tmp_path: Path, text: str) -> None:
    # The strip's .unused() is the first one in the file.
    head, _, tail = text.partition(".unused(")
    marks, _, rest = tail.partition(")\n")
    late = f"{head}\n{rest}TB.unused({marks})\n"
    _, built = build_any(tmp_path, late)
    _, first = build_any(tmp_path, text)
    assert built.findings == []
    assert [w[:3] for w in wire_list(built)] == [w[:3] for w in wire_list(first)]


@pytest.mark.parametrize("text", GOOD.values(), ids=GOOD)
def test_a_second_build_changes_nothing(tmp_path: Path, text: str) -> None:
    path, built = build_any(tmp_path, text)
    ferrule.write_lock(built)
    second = ferrule.build(ferrule.record(path))
    assert wire_list(second) == wire_list(built)
    assert picks(second) == picks(built)
    assert not ferrule.write_lock(second)
    assert second.findings == []


# ── a mark on a terminal that rows wire on both sides ───────────────────

R2_ON_TB2 = R2N.replace("N1", "TB[2]")
ORED = f"{SWITCHED}\n{LS2}"
# A cable is declared outside the Location blocks, on the line before the sheet.
CABLE = 'CBL1 = Cable("CBL1", cores=4, ends=(MAIN, Location("Field")))'
# Each drawing, the terminal that it marks, and the lines of the rows on the terminal.
WIRED_CASES = {
    "feed and power": (
        spare("2", "with power(P): feed(TB[2])\nwith power(TB[2]): load(R1)"),
        "TB[2]",
        [9, 10],
    ),
    "wire header": (
        spare("2", "with power(P):\n    with wire(LS1, TB[2]): load(R1)", SWITCHED),
        "TB[2]",
        [11],
    ),
    "feed and ret=": (
        spare("2", "with power(N2): feed(TB[2])\nwith power(P, ret=TB[2]): load(R2)", R2),
        "TB[2]",
        [9, 10],
    ),
    "feed and .pin()": (
        spare("2", "with power(N2): feed(TB[2])\nwith power(P): load(R2)", R2_ON_TB2),
        "TB[2]",
        [7, 9],
    ),
    "bank": (
        spare('"6.3"', 'with power(P): feed(TB["6.3"])\nwith power(TB["6.3"]): load(R1)'),
        'TB["6.3"]',
        [9, 10],
    ),
    "Or branch": (
        spare("2", "with power(P):\n    with wire(Or(And(LS1, TB[2]), LS2)): load(R1)", ORED),
        "TB[2]",
        [12],
    ),
    # The row names 6.3 in the middle of the row, so the mark is wrong, even though
    # the wire to R1 leaves the bank from 6.1.
    "Or branch on a bank terminal": (
        spare(
            '"6.3"',
            'with power(P):\n    with wire(Or(And(LS1, TB["6.3"]), And(LS2, TB["6.1"]))): load(R1)',
            ORED,
        ),
        'TB["6.3"]',
        [12],
    ),
    "named point": (
        spare(
            "2",
            "with power(P):\n    with wire(LS1, TB[2]) as X: pass\nwith power(X): load(R1)",
            SWITCHED,
        ),
        "TB[2]",
        # Only the header names TB[2]. The row from X names the point.
        [11],
    ),
    "cable core": (
        spare(
            "2", "with power(P):\n    with wire(LS1, TB[2], CBL1[1]): load(R1)", SWITCHED
        ).replace('with Sheet("S"):', f'{CABLE}\nwith Sheet("S"):'),
        "TB[2]",
        [12],
    ),
}
WIRED = {name: text for name, (text, _, _) in WIRED_CASES.items()}


@pytest.mark.parametrize(("text", "terminal", "lines"), WIRED_CASES.values(), ids=WIRED_CASES)
def test_a_mark_on_a_terminal_wired_on_both_sides_is_an_error(
    tmp_path: Path, text: str, terminal: str, lines: list[int]
) -> None:
    path, built = build_any(tmp_path, text)
    assert [f.code for f in built.findings] == ["unused-connected"]
    error = found(built.findings, "unused-connected", path, 6)
    assert (
        error.problem == f"The rows wire {terminal} on both sides, so its .unused() mark is wrong."
    )
    mark = terminal.removeprefix("TB[").removesuffix("]")
    assert caret_text(error) == mark
    assert error.hint == f"remove {mark} from .unused(), or remove the wire on one side"
    assert [frame.where.line for frame in error.frames[1:]] == lines


@pytest.mark.parametrize(("text", "terminal", "lines"), WIRED_CASES.values(), ids=WIRED_CASES)
def test_without_the_mark_both_sides_are_fine(
    tmp_path: Path, text: str, terminal: str, lines: list[int]
) -> None:
    mark = terminal.removeprefix("TB[").removesuffix("]")
    _, built = build_any(tmp_path, text.replace(f".unused({mark})", "", 1))
    assert built.findings == []


@pytest.mark.parametrize("pin_first", [True, False])
def test_a_screw_wire_drawn_twice_still_counts(tmp_path: Path, pin_first: bool) -> None:
    # A row and a `.pin()` both draw R1:A1 to TB:2, and another row starts from TB:2.
    pin = 'R1.pin("A1", TB[2])'
    rows = 'with power(P): load(R1)\nwith power(R1["A1"]): feed(TB[2])\nwith power(TB[2]): load(R2)'
    devices = f"{R1N}\n{R2N}" + (f"\n{pin}" if pin_first else "")
    text = spare("2", rows + ("" if pin_first else f"\n{pin}"), devices)
    _, built = build_any(tmp_path, text)
    assert [f.code for f in built.findings] == ["unused-connected"]


def test_two_feeds_on_a_marked_terminal_are_one_side(tmp_path: Path) -> None:
    rows = "with power(P): feed(TB[2])\nwith power(P): feed(TB[2])"
    _, built = build_any(tmp_path, spare("2", rows, ""))
    assert built.findings == []


# ── a wire that two rows draw in opposite directions ────────────────────

CORE = 'CBL1 = Cable("CBL1", cores=["BN", "BU"], ends=(MAIN, Location("Field")))'
BOTH_WAYS_ROWS = ["with power(TB[2]): feed(TB[3])", "with power(TB[3]): feed(TB[2])"]
# The marking, the rows and whether a cable is declared. The wire between TB[2] and
# the other place is drawn both ways, and TB[2] has one more wire.
BOTH_WAYS_CASES = {
    "on to R1, with P on TB[3]": (
        "2",
        [*BOTH_WAYS_ROWS, "with power(TB[2]): load(R1)", "with power(P): feed(TB[3])"],
        False,
    ),
    "on to R1, with no feed": ("2", [*BOTH_WAYS_ROWS, "with power(TB[2]): load(R1)"], False),
    "P on TB[2]": (
        "2",
        [*BOTH_WAYS_ROWS, "with power(P): feed(TB[2])", "with power(TB[3]): load(R1)"],
        False,
    ),
    "bank": (
        '"6.3"',
        [
            'with power(TB["6.3"]): feed(TB["6.1"])',
            'with power(TB["6.1"]): feed(TB["6.3"])',
            'with power(TB["6.3"]): load(R1)',
            'with power(P): feed(TB["6.1"])',
        ],
        False,
    ),
    "cable core": (
        "2",
        [
            "with power(TB[2]): feed(CBL1.BN)",
            "with power(CBL1.BN): feed(TB[2])",
            "with power(TB[2]): load(R1)",
            "with power(P): feed(CBL1.BN)",
        ],
        True,
    ),
}


def both_ways(marks: str, rows: list[str] | tuple[str, ...], cable: bool) -> str:
    """Return a drawing with *rows* in this order, and with the cable CBL1 if *cable*."""
    text = spare(marks, "\n".join(rows))
    return text.replace('with Sheet("S"):', f'{CORE}\nwith Sheet("S"):') if cable else text


BOTH_WAYS = {
    name: both_ways(marks, rows, cable) for name, (marks, rows, cable) in BOTH_WAYS_CASES.items()
}


@pytest.mark.parametrize(("marks", "rows", "cable"), BOTH_WAYS_CASES.values(), ids=BOTH_WAYS_CASES)
def test_a_wire_drawn_both_ways_is_an_error_in_every_order(
    tmp_path: Path, marks: str, rows: list[str], cable: bool
) -> None:
    results = set()
    for order in itertools.permutations(rows):
        _, built = build_any(tmp_path, both_ways(marks, order, cable))
        codes = [f.code for f in built.findings]
        assert "unused-connected" in codes, order
        results.add(tuple(sorted(codes)))
    assert len(results) == 1


# TB[2] has one wire, to TB[3]. But one row feeds TB[2] and another starts from it,
# so the rows wire both of its sides.
ONE_WIRE_ROWS = [*BOTH_WAYS_ROWS, "with power(P): feed(TB[3])"]
# test_resolve.py builds these texts with their rows in other orders too.
BOTH_WAYS_TEXTS = {**BOTH_WAYS, "one wire": both_ways("2", ONE_WIRE_ROWS, False)}


def test_one_wire_drawn_both_ways_is_an_error(tmp_path: Path) -> None:
    for order in itertools.permutations(ONE_WIRE_ROWS):
        _, built = build_any(tmp_path, both_ways("2", order, False))
        assert "unused-connected" in [f.code for f in built.findings], order


# ── other findings stay ─────────────────────────────────────────────────


def test_an_unmarked_terminal_keeps_its_finding(tmp_path: Path) -> None:
    rows = "with power(TB[2]): load(R1)\nwith power(TB[3]): load(R2)"
    path, built = build_any(tmp_path, spare("2", rows, f"{R1N}\n{R2N}"))
    assert [f.code for f in built.findings] == ["not-fed"]
    found(built.findings, "not-fed", path, 11)


def test_a_mark_with_no_wire_feeds_nothing(tmp_path: Path) -> None:
    # 6.3 is on the bank's point, and no wire is on it, so nothing feeds the bank.
    path, built = build_any(tmp_path, spare('"6.3"', 'with power(TB["6.1"]): load(R1)'))
    assert [f.code for f in built.findings] == ["not-fed"]
    found(built.findings, "not-fed", path, 9)


def test_two_circuits_on_a_marked_terminal_are_an_error(tmp_path: Path) -> None:
    rows = "with power(P): feed(TB[2])\nwith power(N2): feed(TB[2])"
    _, built = build_any(tmp_path, spare("2", rows, ""))
    assert [f.code for f in built.findings] == ["rows-joined"]


def test_a_marked_terminal_can_be_full(tmp_path: Path) -> None:
    # Three wires bring P to TB[2]: one from P, and one from each of TB[1] and TB[3].
    rows = (
        "with power(P):\n    feed(TB[1])\n    feed(TB[2])\n    feed(TB[3])\n"
        "with power(TB[1]): feed(TB[2])\nwith power(TB[3]): feed(TB[2])"
    )
    _, built = build_any(tmp_path, spare("2", rows, ""))
    assert [f.code for f in built.findings] == ["terminal-full"]


# ── the build does not pick a marked terminal ───────────────────────────


def test_a_bare_strip_never_picks_a_marked_terminal(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, GOOD["bare strip"])
    assert picks(built) == {"TB LS1:14 R1:A1": 3}


def test_a_bank_never_picks_a_marked_terminal(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, GOOD["bank"])
    assert sorted(map(str, picks(built).values())) == ["6.2", "6.2", "6.3"]


def test_without_the_marks_the_build_picks_them(tmp_path: Path) -> None:
    _, bare = build_any(tmp_path, GOOD["bare strip"].replace(".unused(1, 2)", "", 1))
    _, bank = build_any(tmp_path, GOOD["bank"].replace('.unused("6.1")', "", 1))
    assert picks(bare) == {"TB LS1:14 R1:A1": 1}
    assert sorted(map(str, picks(bank).values())) == ["6.1", "6.1", "6.2"]


@pytest.mark.parametrize(
    ("rows", "devices", "marks", "terminal"),
    [
        ("with power(P):\n    with wire(LS1, TB): load(R1)", SWITCHED, "1", "TB:1"),
        ("with power(P): feed(TB.N)\nwith power(TB.N): load(R1)", R1N, '"6.1"', "TB:6.1"),
    ],
    ids=["separate", "bank"],
)
def test_a_lock_entry_on_a_marked_terminal_is_an_error(
    tmp_path: Path, rows: str, devices: str, marks: str, terminal: str
) -> None:
    path, built = build_any(tmp_path, spare("", rows, devices))
    assert built.findings == []
    ferrule.write_lock(built)
    path.write_text(spare(marks, rows, devices), encoding="utf-8")
    again = ferrule.build(ferrule.record(path))
    assert {f.code for f in again.findings} == {"lock-terminal"}
    hint = f".unused() marks {terminal}, so delete the entry to let the build pick"
    assert {f.hint for f in again.findings} == {hint}


# ── mistakes in a marking ───────────────────────────────────────────────

# Each marking, the code of its finding, the finding's label and its hint.
MISTAKES = {
    "not on the strip": (
        "9",
        "unknown-part",
        "TB has no terminal marked 9",
        'mark one of its terminals: 1 to 4, "6.1", "6.2", "6.3"',
    ),
    "number in quotes": ('"2"', "unknown-part", 'TB has no terminal marked "2"', "write 2"),
    "float": (
        "6.3",
        "pin-what",
        "can't name a terminal",
        'write a marking that has a dot in quotes, such as "6.3"',
    ),
    "bank": (
        '"N"',
        "pin-what",
        "TB.N is a bank, and .unused() marks one terminal",
        'mark one terminal of the bank: "6.1", "6.2", "6.3"',
    ),
    "nothing": (
        "",
        "pin-what",
        "names no terminal",
        "write the marking of each terminal that has one side empty, such as TB.unused(1)",
    ),
}


@pytest.mark.parametrize(("marks", "code", "label", "hint"), MISTAKES.values(), ids=MISTAKES)
def test_a_wrong_marking_is_a_finding_and_the_run_goes_on(
    tmp_path: Path, marks: str, code: str, label: str, hint: str
) -> None:
    rows = "with power(TB[2]): load(R1)\nwith power(TB[3]): load(R2)"
    text = spare("2", rows, f"{R1N}\n{R2N}").replace(".unused(2)", f".unused(2).unused({marks})")
    path, built = build_any(tmp_path, text)
    # The good marking still counts, and the row from TB[3] still has its finding.
    assert sorted(f.code for f in built.findings) == sorted([code, "not-fed"])
    mistake = found(built.findings, code, path, 6)
    assert (mistake.frames[0].label, mistake.hint) == (label, hint)


def test_a_marking_that_terminals_of_a_bank_share_is_a_finding(tmp_path: Path) -> None:
    strip = 'TB = Strip("TB", [Bank("N", [3, 3, 4])])'
    path, built = build_any(tmp_path, spare("3", "with power(TB[4]): load(R1)", strip=strip))
    assert sorted(f.code for f in built.findings) == ["not-fed", "pin-what"]
    mistake = found(built.findings, "pin-what", path, 6)
    assert mistake.frames[0].label == "2 terminals of TB.N are marked 3"
    assert mistake.hint == "give the terminal that has one side empty a marking of its own"


def test_a_strip_with_no_list_has_no_terminal_to_mark(tmp_path: Path) -> None:
    path, built = build_any(
        tmp_path, spare("1", "with power(P): load(R1)", strip='TB = Strip("TB")')
    )
    mistake = found(built.findings, "unknown-part", path, 6)
    assert mistake.hint == 'list its terminals: TB = Strip("TB", [Terminals(10)])'


@pytest.mark.parametrize(
    ("ref", "hint"),
    [("TB[3]", "write 3"), ('TB["6.2"]', 'write "6.2"')],
    ids=["separate", "bank"],
)
def test_a_terminal_in_place_of_its_marking_is_a_finding(
    tmp_path: Path, ref: str, hint: str
) -> None:
    rows = "with power(TB[2]): load(R1)\nwith power(TB[3]): load(R2)"
    path, built = build_any(tmp_path, spare("2", rows, f"{R1N}\n{R2N}\nTB.unused({ref})"))
    assert sorted(f.code for f in built.findings) == ["not-fed", "pin-what"]
    mistake = found(built.findings, "pin-what", path, 9)
    assert (mistake.frames[0].label, mistake.hint) == ("a terminal, not its marking", hint)
    assert caret_text(mistake) == ref


# ── "unused" is the name of the method ──────────────────────────────────


def test_a_bank_cannot_be_called_unused(tmp_path: Path) -> None:
    strip = 'TB = Strip("TB", [Bank("unused", 2)])'
    with pytest.raises(RecordError) as caught:
        build_any(tmp_path, spare("", "with power(P): load(R1)", strip=strip))
    assert caught.value.finding.frames[0].label == "a bank can't be called 'unused'"
    assert caught.value.finding.hint == (
        "give the bank another name, because .unused() already uses that name"
    )


UNUSED_MARKED = {
    "separate": 'TB = Strip("TB", [Terminals(["unused", "A"])])',
    "bank": 'TB = Strip("TB", [Bank("N", ["unused", "x"])])',
}


@pytest.mark.parametrize("strip", UNUSED_MARKED.values(), ids=UNUSED_MARKED)
def test_a_marking_unused_is_written_in_brackets(tmp_path: Path, strip: str) -> None:
    rows = 'with power(P):\n    with wire(LS1, TB["unused"]): load(R1)'
    _, built = build_any(tmp_path, spare("", rows, SWITCHED, strip))
    assert built.findings == []
    assert ("LS1:14", "TB:unused") in {w[1:3] for w in wire_list(built)}


# Each place where a terminal goes: the rows, the devices, the code and the line.
METHOD_IN_PLACE = {
    "wire header": (
        "with power(P):\n    with wire(LS1, TB.unused): load(R1)",
        SWITCHED,
        "bad-item",
        11,
    ),
    "lines in parentheses": (
        "with power(P):\n    with wire(LS1, (TB.unused,)): load(R1)",
        SWITCHED,
        "bad-item",
        11,
    ),
    "ret=": ("with power(P, ret=TB.unused): load(R1)", SWITCHED, "bad-item", 10),
    ".pin()": ("with power(P): load(R1)", f"{SWITCHED}\nLS1.pin(13, TB.unused)", "pin-target", 9),
}


@pytest.mark.parametrize("strip", UNUSED_MARKED.values(), ids=UNUSED_MARKED)
@pytest.mark.parametrize(
    ("rows", "devices", "code", "line"), METHOD_IN_PLACE.values(), ids=METHOD_IN_PLACE
)
def test_the_method_in_place_of_a_terminal_gets_the_brackets_as_its_hint(
    tmp_path: Path, strip: str, rows: str, devices: str, code: str, line: int
) -> None:
    path, built = build_any(tmp_path, spare("", rows, devices, strip))
    mistake = found(built.findings, code, path, line)
    assert (mistake.frames[0].label, mistake.hint) == (
        "TB.unused is not a terminal",
        'write TB["unused"]',
    )


def test_the_method_in_a_row_on_a_strip_with_no_such_marking(tmp_path: Path) -> None:
    rows = "with power(P):\n    with wire(LS1, TB.unused): load(R1)"
    path, built = build_any(tmp_path, spare("", rows, SWITCHED))
    mistake = found(built.findings, "bad-item", path, 11)
    assert mistake.hint == "name one terminal or bank: TB.N, TB[1] to TB[4]"
