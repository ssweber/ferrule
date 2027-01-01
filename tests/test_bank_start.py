"""A bank that starts at one of its terminals: `TB["6.."]`, and a run on one level, `X1["6.3..8.3"]`.

test_resolve.py builds the texts in GOOD with their rows in other orders.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from refused import refused
from test_build import caret_text, codes
from test_ret import LS1, R1, panel
from test_strips import LS2, R1N, R2N, build_any, wires
from test_terminals import MOTOR, again, lock_of, picks

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.page import draw, package
from ferrule.svg import svg

LS3 = LS1.replace("LS1", "LS3")
SWITCHES = f"{LS1}\n{LS2}\n{LS3}"
LEVELS = (
    "from ferrule.hardware.automationdirect import KN_TL14\n"
    'TB = Strip("TB", part=KN_TL14, P=Bank(10, level=1), N=Bank(10, level=2), '
    "S=Terminals(10, level=3))"
)
FEEDS = "with power(P): feed(TB.P)\nwith power(N1): feed(TB.N)\n"


def coils(first: int, last: int) -> str:
    return "\n".join(R1.replace("R1", f"R{n}") for n in range(first, last + 1))


def block(ret: str, first: int, last: int) -> str:
    """Return a block from P whose loads R*first* to R*last* return to *ret*."""
    rows = "".join(f"    load(R{n})\n" for n in range(first, last + 1))
    return f"with power(P, ret={ret}):\n{rows}"


def returns(built: BuiltProject, n: int, bank: str = "TB:N") -> list[int | str]:
    """Return the terminals of the returns of R1 to R*n*."""
    got = picks(built)
    return [got[f"{bank} R{i}:A2"] for i in range(1, n + 1)]


def bank(items: str, rows: str, n: int) -> str:
    return panel(f'TB = Strip("TB", {items})\n{coils(1, n)}', rows)


# The panel of the issue: the coils return at 6, 7 and 8.
ISSUE = panel(
    f'TB = Strip("TB", P=Bank(4), N=Bank(8))\n{SWITCHES}\n{coils(1, 3)}',
    FEEDS + 'with power(TB.P, ret=TB["6.."]):\n'
    "    with wire(LS1.no): load(R1)\n    with wire(LS2.no): load(R2)\n    with wire(LS3.no): load(R3)",
)
LEVELED = panel(
    f"{LEVELS}\n{SWITCHES}\n{coils(1, 3)}",
    FEEDS + 'with power(TB.P, ret=TB["6.2.."]):\n'
    "    with wire(LS1.no): load(R1)\n    with wire(LS2.no): load(R2)\n    with wire(LS3.no): load(R3)",
)
FEED_N = "with power(N1): feed(TB.N)\n"
WRAPS = bank("N=Bank(4)", FEED_N + block('TB["3.."]', 1, 4), 4)
SHARED = bank("N=Bank(8)", FEED_N + block('TB["6.."]', 1, 2) + block('TB["6.."]', 3, 5), 5)
GOOD = {"issue": ISSUE, "levels": LEVELED, "wraps": WRAPS, "two blocks": SHARED}


@pytest.mark.parametrize(
    ("text", "want"),
    [
        (ISSUE, [6, 7, 8]),
        (LEVELED, ["6.2", "7.2", "8.2"]),
        (WRAPS, [3, 4, 1, 2]),
        # The name has one count, so the second block goes on where the first one stops.
        (SHARED, [6, 7, 8, 1, 2]),
        # The feed of TB.N has terminal 1 for itself.
        (SHARED.replace("Bank(8)", "Bank(8, wires=1)"), [6, 7, 8, 2, 3]),
        (bank('N=Bank(["A", "B", "C"])', FEED_N + block('TB["B.."]', 1, 3), 3), ["B", "C", "A"]),
        # The bank fills up before the one that a comb joins to it. The comb takes a place on 2,
        # and the feed of TB.N takes one on 1.
        (
            bank("N=Bank(2), J=Comb(), M=Bank(3)", FEED_N + block('TB["2.."]', 1, 4), 4),
            [2, 1, 3, 4],
        ),
    ],
    ids=["issue", "levels", "wraps", "two blocks", "one wire each", "markings", "comb"],
)
def test_the_wires_land_from_the_start_on(tmp_path: Path, text: str, want: list[object]) -> None:
    _, built = build_any(tmp_path, text)
    assert built.errors == []
    assert returns(built, len(want)) == want


def test_the_count_follows_the_file_for_field_wires_and_panel_wires(tmp_path: Path) -> None:
    """R2 is on the machine and R1 and R3 are in the panel. TB.N gives the field wire the first."""
    text = panel(
        f'TB = Strip("TB", N=Bank(8))\n{coils(1, 1)}\n{coils(3, 3)}',
        FEED_N + block('TB["6.."]', 1, 3),
    )
    field = f'with Location("Machine"):\n    {coils(2, 2)}\nwith Sheet("S")'
    text = text.replace('with Sheet("S")', field)
    _, built = build_any(tmp_path, text)
    assert built.errors == []
    assert returns(built, 3) == [6, 7, 8]


def test_rows_count_in_the_order_of_the_file_then_returns_then_pins(tmp_path: Path) -> None:
    start = 'TB["6.."]'
    row = f"with power({start}): load(R1)\n"
    row += f"with power({start}), wire(LS1.no): load(R2)\n"
    row += f"with power(P), wire({start}, LS2.no): load(R3)\n"
    devices = f'TB = Strip("TB", P=Bank(12))\n{SWITCHES}\n{coils(1, 3)}'
    text = panel(devices, f"with power(P): feed({start})\n{row}")
    _, built = build_any(tmp_path, text)
    got = picks(built)
    ends = ("R1:A1", "LS1:13", "LS2:13")
    assert [got[f"TB:P {end}"] for end in ends] == [6, 7, 8], got

    pins = "".join(f"R{n}.pin(Return, {start})\n" for n in (1, 2))
    text = bank("N=Bank(12)", f"{pins}{FEED_N}{block(start, 3, 4)}", 4)
    _, built = build_any(tmp_path, text)
    assert returns(built, 4) == [8, 9, 6, 7]


@pytest.mark.parametrize("text", GOOD.values(), ids=GOOD)
def test_a_second_build_changes_nothing(tmp_path: Path, text: str) -> None:
    before = lock_of(tmp_path, text)
    built = again(tmp_path, text)
    assert picks(built) == before
    assert {t.origin for t in built.terminals} == {"lock"}
    assert not ferrule.write_lock(built)


@pytest.mark.parametrize("first", ["TB.N", 'TB["6.."]'])
def test_the_order_of_two_blocks_moves_no_wire_of_the_one_with_a_start(
    tmp_path: Path, first: str
) -> None:
    # The wires of TB.N go to the terminals with the fewest wires, so they leave 6 and 7 alone.
    start, rest = block('TB["6.."]', 1, 2), block("TB.N", 3, 7)
    rows = start + rest if first == 'TB["6.."]' else rest + start
    _, built = build_any(tmp_path, bank("N=Bank(8)", FEED_N + rows, 7))
    assert returns(built, 7) == [6, 7, 1, 2, 3, 4, 5]


def test_a_terminal_in_the_lock_stays(tmp_path: Path) -> None:
    (tmp_path / "panel.ferrule.lock").write_text(
        '[terminals]\n"TB:N R1:A2" = "8"\n"TB:N R2:A2" = "6"\n', encoding="utf-8"
    )
    # R3 goes to the first terminal from 6 on that has no wire of this name.
    assert returns(again(tmp_path, ISSUE), 3) == [8, 6, 7]


def test_a_name_in_a_variable_has_one_count_too(tmp_path: Path) -> None:
    text = bank("N=Bank(8)", FEED_N + block("COM", 1, 2) + block("COM", 3, 4), 4)
    text = text.replace('with Sheet("S")', 'COM = TB["6.."]\nwith Sheet("S")')
    assert returns(again(tmp_path, text), 4) == [6, 7, 8, 1]


R2 = R1.replace("R1", "R2")


def machine(rows: str) -> str:
    """Return a drawing with the bank A of TB in the panel, and the switches of *rows* outside it."""
    loads = [r for name, r in (("R1", R1N), ("R2", R2N)) if name in rows]
    switches = [s for name, s in (("LS1", LS1), ("LS2", LS2), ("LS3", LS3)) if name in rows]
    field = 'with Location("Machine"):\n' + "".join(f"    {s}\n" for s in switches)
    text = panel("\n".join(['TB = Strip("TB", A=Bank(6))', *loads]), rows)
    return text.replace('with Sheet("S")', f'{field}with Sheet("S")') if switches else text


@pytest.mark.parametrize(
    ("text", "want"),
    [
        # The wires that come in and the wires that leave have a count each, as for TB.A.
        (
            machine(
                'with power(P): feed(TB["4.."])\nwith power(TB["4.."]):\n    load(R1)\n    load(R2)'
            ),
            {"P": 4, "R1:A1": 4, "R2:A1": 5},
        ),
        # The field wires that leave one name get a terminal each. The first shares the feed's.
        (
            machine(
                'with power(P):\n    with wire(TB["4.."], Or(LS1.no, LS2.no, LS3.no)): load(R1)'
            ),
            {"P": 4, "LS1:13": 4, "LS2:13": 5, "LS3:13": 6},
        ),
        # The wire that arrives and the wire that leaves are at one terminal.
        (
            machine('with power(P):\n    with wire(LS1.no, TB["5.."]): load(R1)'),
            {"LS1:14": 5, "R1:A1": 5},
        ),
        # Each row that writes the name goes on with the count.
        (
            machine(
                "with power(P): feed(TB.A)\nwith power(P):\n"
                '    with wire(Or(And(TB["4.."], LS1.no), And(TB["4.."], LS2.no), And(TB["4.."], LS3.no))): '
                "load(R1)"
            ),
            {"LS1:13": 4, "LS2:13": 5, "LS3:13": 6},
        ),
        # The branches of an Or meet at the bank.
        (
            machine(
                "with power(P):\n"
                '    with wire(Or(And(LS1.no, TB["3.."]), And(LS2.no, TB["3.."]))): load(R1)'
            ),
            {"LS1:14": 3, "R1:A1": 3, "LS2:14": 4},
        ),
    ],
    ids=["feed and power", "wire, then an Or", "wire", "three names", "branches"],
)
def test_each_place_that_can_name_a_bank(tmp_path: Path, text: str, want: dict[str, int]) -> None:
    _, built = build_any(tmp_path, text)
    assert built.errors == []
    got = picks(built)
    assert {end: got[f"TB:A {end}"] for end in want} == want


def test_two_pins_go_on_with_one_count(tmp_path: Path) -> None:
    pinned = [r.replace(".spare", '.pin(Return, TB["6.."]).spare') for r in (R1, R2)]
    text = panel(
        'TB = Strip("TB", N=Bank(8))\n' + "\n".join(pinned),
        FEED_N + "with power(P):\n    load(R1)\n    load(R2)",
    )
    _, built = build_any(tmp_path, text)
    assert built.errors == []
    assert returns(built, 2) == [6, 7]


def drawn(built: BuiltProject) -> list[str]:
    made = package(built)
    assert [f.code for f in made.findings if f.code == "page-mismatch"] == []
    return [svg(draw(built, page)) for page in made.pages]


def test_the_page_draws_the_bank_as_its_name_does(tmp_path: Path) -> None:
    # The count of TB.N starts at 5, its first terminal, too.
    start = ISSUE.replace("6..", "5..")
    said, pages = [], []
    for text in (start, start.replace('TB["5.."]', "TB.N")):
        _, built = build_any(tmp_path, text)
        said.append((codes(built), wires(built), picks(built)))
        pages.append(drawn(built))
    assert said[0] == said[1]
    assert pages[0] == pages[1]


def test_a_bank_with_no_number_has_its_own_name_on_the_page(tmp_path: Path) -> None:
    pages = []
    for ret in ("TB.N", 'TB["1.."]'):
        _, built = build_any(tmp_path, bank("N=Bank(4)", block(ret, 1, 2), 2))
        pages.append(drawn(built))
    assert pages[0] == pages[1]


THREE = "P=Bank(4), N=Bank(6), T=Terminals(3)"
EACH = 'start at a terminal of a bank: TB["1.."] to TB["4.."], TB["5.."] to TB["10.."]'


@pytest.mark.parametrize(
    ("strip", "name", "label", "hint"),
    [
        (THREE, 'TB["12.."]', "TB[12] is in no bank", "write TB[12]"),
        (THREE, 'TB["99.."]', 'TB has no TB["99.."]', EACH),
        (THREE, 'TB["N.."]', 'TB has no TB["N.."]', EACH),
        (THREE, 'TB[".."]', 'TB has no TB[".."]', EACH),
        (THREE, 'TB["..6"]', 'TB has no TB["..6"]', 'write TB["6.."] to start at TB[6]'),
        (THREE, 'TB["6..."]', 'TB has no TB["6..."]', 'write TB["6.."] to start at TB[6]'),
        ("T=Terminals(3)", 'TB["9.."]', 'TB has no TB["9.."]', "TB[1] to TB[3]"),
        (
            LEVELS,
            'TB["6.."]',
            "TB has 3 terminals at position 6",
            'start on one level: TB["6.1.."] or TB["6.2.."]',
        ),
        (LEVELS, 'TB["6.3.."]', 'TB["6.3"] is in no bank', 'write TB["6.3"]'),
    ],
)
def test_a_start_with_a_mistake(
    tmp_path: Path, strip: str, name: str, label: str, hint: str
) -> None:
    devices = strip if strip == LEVELS else f'TB = Strip("TB", {strip})'
    text = panel(f"{devices}\n{R1}", f"with power(P, ret={name}): load(R1)")
    _, built = build_any(tmp_path, text)
    finding = refused(built)
    assert finding.code == "unknown-part"
    assert finding.where.line == text[: text.index("with power")].count("\n") + 1
    assert caret_text(finding) == name
    assert label in (finding.frames[0].label or "")
    assert hint in finding.hint


def test_the_hint_of_another_finding_writes_the_start_again(tmp_path: Path) -> None:
    # A name in the file for the bank alone is not the name of a start in it.
    text = bank("A=Bank(4)", 'with power(P): feed(TB["2.."])', 1)
    for bound, want in (("ALL = TB.A", 'TB["2.."]'), ('MID = TB["2.."]', "MID")):
        _, built = build_any(tmp_path, text.replace('with Sheet("S")', f'{bound}\nwith Sheet("S")'))
        (finding,) = [f for f in built.findings if f.code == "not-started"]
        assert f"with power({want})" in finding.hint


# ── a run on one level ──────────────────────────────────────────────────

THREE_LEVELS = MOTOR.replace(
    "T=Terminals(4)", "S=Terminals(10, level=3), M=Terminals(10, level=2), T=Terminals(10)"
)


def test_a_run_on_one_level(tmp_path: Path) -> None:
    built = []
    for run in ('TB["6.3..8.3"]', '(TB["6.3"], TB["7.3"], TB["8.3"])'):
        built.append(build_any(tmp_path, THREE_LEVELS.format(run=run))[1])
    assert built[0].errors == []
    assert wires(built[0]) == wires(built[1])
    assert {("L1", "TB:6.3"), ("L2", "TB:7.3"), ("L3", "TB:8.3")} <= {
        (a, b) for a, b, _ in wires(built[0])
    }


@pytest.mark.parametrize(
    ("run", "label", "hint"),
    [
        ("8.3..6.3", '"8.3..6.3" counts down', 'write the low end first: TB["6.3..8.3"]'),
        ("9.3..11.3", "TB has no TB['11.3']", 'TB["1.3"] to TB["10.3"]'),
        (
            "6.1..8.3",
            '"6.1..8.3" goes from level 1 to level 3',
            "write the same level at both ends, or name each terminal in parentheses",
        ),
        (
            "6.1..6.3",
            '"6.1..6.3" goes from level 1 to level 3',
            "write the same level at both ends, or name each terminal in parentheses",
        ),
    ],
)
def test_a_run_on_levels_with_a_mistake(tmp_path: Path, run: str, label: str, hint: str) -> None:
    _, built = build_any(tmp_path, THREE_LEVELS.format(run=f'TB["{run}"]'))
    finding = refused(built)
    assert finding.frames[0].label == label
    assert hint in finding.hint
