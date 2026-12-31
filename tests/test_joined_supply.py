"""A supply with two + screws and two - screws, and the supply joins each pair inside.

Many DIN-rail supplies are built this way, and each screw can take its own
wire. The two + screws are one point, and so are the two - screws.
test_resolve.py builds the same texts with their rows and declarations in
other orders.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from any_lock import write_any_lock
from test_build import build_text, caret_text, codes, found
from test_ret import R1, R2, panel
from test_screws import points
from test_strips import build_any, wires
from texts import printed

import ferrule
from ferrule.built import BuiltProject

SUPPLY = (
    "from ferrule.device import Device\n"
    "from ferrule.parts import Joins, Source, Transform\n"
    "class Psp(Device):\n"
    '    inp = Transform("L", "N", default=True)\n'
    '    pos = Source("+V1")\n'
    '    pos2 = Source("+V2")\n'
    '    neg = Source("-V1", minus=True)\n'
    '    neg2 = Source("-V2", minus=True)\n'
    '    plus = Joins("+V1", "+V2")\n'
    '    minus = Joins("-V1", "-V2")\n'
    'PS1 = Psp("PS1")'
)
PS2 = 'PS2 = Psp("PS2")'
TB = 'TB = Strip("TB", T=Terminals(1, wires=3))'
FEED = "with power(P, N1): load(PS1)\n"

GOOD = {
    "a wire from each screw": panel(
        f"{SUPPLY}\n{R1}\n{R2}",
        FEED + 'with power(PS1["+V1"], ret=PS1["-V1"]): load(R1)\n'
        'with power(PS1["+V2"], ret=PS1["-V2"]): load(R2)',
    ),
    "named outputs and a second screw": panel(
        f'{SUPPLY}\nDC_24V, DC_0V = PS1.pos("24vdc"), PS1.neg("0vdc")\n{R1}\n{R2}',
        FEED + "with power(DC_24V, ret=DC_0V): load(R1)\n"
        'with power(PS1["+V2"], ret=PS1["-V2"]): load(R2)',
    ),
    "one name on both screws": panel(
        f"{SUPPLY}\n{R1}\n{R2}",
        FEED + 'with power(PS1.pos("24vdc"), ret=PS1.neg("0vdc")): load(R1)\n'
        'with power(PS1.pos2("24vdc"), ret=PS1.neg2("0vdc")): load(R2)',
    ),
    "both + screws feed one load": panel(
        f"{SUPPLY}\n{R1}",
        FEED + 'with power(PS1["+V1"], ret=PS1["-V1"]): load(R1)\nwith power(PS1["+V2"]): load(R1)',
    ),
    "a ret= to each - screw for one load": panel(
        f"{SUPPLY}\n{R1}",
        FEED + 'with power(PS1["+V1"], ret=PS1["-V1"]): load(R1)\n'
        'with power(PS1["+V2"], ret=PS1["-V2"]): load(R1)',
    ),
    "both + screws feed one terminal": panel(
        f"{SUPPLY}\n{TB}\n{R1}",
        FEED + 'with power(PS1["+V1"]): feed(TB[1])\n'
        'with power(PS1["+V2"]): feed(TB[1])\n'
        'with power(TB[1], ret=PS1["-V2"]): load(R1)',
    ),
    "the minus screws of two supplies": panel(
        f'{SUPPLY}\n{PS2}\n{R1}\n{R2}\nPS2.pin("-V1", PS1["-V2"])',
        FEED + "with power(P, N1): load(PS2)\n"
        'with power(PS1["+V1"], ret=PS1["-V1"]): load(R1)\n'
        'with power(PS2["+V2"], ret=PS2["-V2"]): load(R2)',
    ),
    "a .pin() to one + screw and a row from the other": panel(
        f'{SUPPLY}\n{R1}\nR1.pin("A1", PS1["+V1"])',
        FEED + 'with power(PS1["+V2"], ret=PS1["-V2"]): load(R1)',
    ),
    "a .pin() to the supply's name and a row from the other screw": panel(
        f'{SUPPLY}\nDC = PS1.pos("24vdc")\n{R1}\nR1.pin("A1", DC)',
        FEED + 'with power(PS1["+V2"], ret=PS1["-V2"]): load(R1)',
    ),
    "a .pin() to each + screw": panel(
        f'{SUPPLY}\n{R1}\nR1.pin("A1", PS1["+V1"])\nR1.pin("A1", PS1["+V2"])\n'
        'R1.pin("A2", PS1["-V1"])',
        FEED,
    ),
}

# The wires that each drawing in GOOD must have, from the screw that its row names.
SCREW_WIRES = {
    "a wire from each screw": {
        ("PS1:+V1", "R1:A1"),
        ("PS1:+V2", "R2:A1"),
        ("PS1:-V1", "R1:A2"),
        ("PS1:-V2", "R2:A2"),
    },
    "named outputs and a second screw": {("PS1:+V2", "R2:A1"), ("PS1:-V2", "R2:A2")},
    "one name on both screws": {("PS1:+V2", "24vdc"), ("PS1:-V2", "0vdc")},
    "both + screws feed one load": {("PS1:+V1", "R1:A1"), ("PS1:+V2", "R1:A1")},
    # The two ret= name one point, so one wire lands on R1:A2.
    "a ret= to each - screw for one load": {
        ("PS1:+V1", "R1:A1"),
        ("PS1:+V2", "R1:A1"),
        ("PS1:-V1", "R1:A2"),
    },
    "both + screws feed one terminal": {("PS1:+V1", "TB:1"), ("PS1:+V2", "TB:1")},
    "a .pin() to one + screw and a row from the other": {
        ("PS1:+V1", "R1:A1"),
        ("PS1:+V2", "R1:A1"),
        ("PS1:-V2", "R1:A2"),
    },
    "a .pin() to the supply's name and a row from the other screw": {
        ("PS1:+V1", "24vdc"),
        ("24vdc", "R1:A1"),
        ("PS1:+V2", "R1:A1"),
        ("PS1:-V2", "R1:A2"),
    },
    "a .pin() to each + screw": {
        ("PS1:+V1", "R1:A1"),
        ("PS1:+V2", "R1:A1"),
        ("PS1:-V1", "R1:A2"),
    },
    "the minus screws of two supplies": {("PS1:-V2", "PS2:-V1")},
}

# Each mistake: the drawing, its finding's code, line and message, and the text at the caret.
MISTAKES = {
    "a + screw wired to a - screw": (
        panel(
            f'{SUPPLY}\n{R1}\nPS1.pin("-V2", PS1["+V2"])',
            FEED + 'with power(PS1["+V1"], ret=PS1["-V1"]): load(R1)',
        ),
        "two-sources",
        18,
        "shorts PS1:+V1 and PS1:-V1",
        'PS1["+V2"]',
    ),
    # PS2's + screws are one point, and a row puts that point on R2:A1. With
    # one + screw on each supply, the same .pin() gets the same finding.
    "a + screw wired to another supply": (
        panel(
            f'{SUPPLY}\n{PS2}\n{R1}\n{R2}\nPS2.pin("+V1", PS1["+V2"])',
            FEED + "with power(P, N1): load(PS2)\n"
            'with power(PS1["+V1"], ret=PS1["-V1"]): load(R1)\n'
            'with power(PS2["+V2"], ret=PS2["-V2"]): load(R2)',
        ),
        "pin-two-points",
        20,
        "PS2:+V1 is already on R2:A1",
        'PS1["+V2"]',
    ),
    "a second - screw on earth, on a supply that may not be grounded": (
        panel(
            f'PE = Rail.earth("PE")\n{SUPPLY}\n{R1}\nPS1.pin("-V2", PE)',
            FEED + 'with power(PS1["+V1"], ret=PS1["-V1"]): load(R1)',
        ),
        "two-sources",
        19,
        "shorts PS1:-V1 and PE",
        "PE",
    ),
    # The .pin() and the row from PS2's other + screw reach the same point.
    "another supply on one load through its join": (
        panel(
            f'{SUPPLY}\n{PS2}\n{R1}\nPS2.pin("+V1", PS1["+V2"])\nPS2.spare("-V1", "-V2")',
            FEED + "with power(P, N1): load(PS2)\n"
            'with power(PS1["+V1"], ret=PS1["-V1"]): load(R1)\n'
            'with power(PS2["+V2"]): load(R1)',
        ),
        "two-sources",
        19,
        "shorts PS1:+V1 and PS2:+V1",
        'PS1["+V2"]',
    ),
    "a load across the two + screws": (
        panel(
            f'{SUPPLY}\n{R1}\nPS1.spare("-V1", "-V2")',
            FEED + 'with power(PS1["+V1"], ret=PS1["+V2"]): load(R1)',
        ),
        "same-supply",
        21,
        "R1 has PS1:+V1 on both sides",
        'PS1["+V2"]',
    ),
}
MISTAKE_TEXTS = {name: case[0] for name, case in MISTAKES.items()}


def point_with(built: BuiltProject, pin: str) -> set[str]:
    """Return the pins of the point that *pin* is on."""
    return next(set(map(str, p.pins)) for p in built.points if pin in map(str, p.pins))


@pytest.mark.parametrize("name", GOOD)
def test_each_wire_stays_on_its_screw(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, GOOD[name], "panel.py")
    ends = {frozenset((start, end)) for start, end, _ in wires(built)}
    assert {frozenset(pair) for pair in SCREW_WIRES[name]} <= ends, wires(built)


@pytest.mark.parametrize("name", GOOD)
def test_the_joined_screws_are_one_point(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, GOOD[name], "panel.py")
    # In the last two, the row and the .pin() of R1:A1 start at two screws.
    expected = {
        "the minus screws of two supplies": [("shared-minus", 20)],
        "a .pin() to one + screw and a row from the other": [("pin-fed-twice", 21)],
        "a .pin() to the supply's name and a row from the other screw": [("pin-fed-twice", 22)],
    }
    assert codes(built) == expected.get(name, [])
    assert {"PS1:+V1", "PS1:+V2"} <= point_with(built, "PS1:+V1")
    assert {"PS1:-V1", "PS1:-V2"} <= point_with(built, "PS1:-V1")
    assert "PS1:-V1" not in point_with(built, "PS1:+V1")


def test_a_name_on_both_screws_names_one_point(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, GOOD["one name on both screws"], "panel.py")
    assert {"PS1:+V1", "PS1:+V2", "R1:A1", "R2:A1"} <= set(printed(built.point("24vdc").pins))
    assert {"PS1:-V1", "PS1:-V2", "R1:A2", "R2:A2"} <= set(printed(built.point("0vdc").pins))


def test_the_minus_screws_of_two_supplies_are_one_minus(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, GOOD["the minus screws of two supplies"], "panel.py")
    note = found(built.findings, "shared-minus", path, 20)
    # Each supply's minus is one source, so the note names two of them.
    assert note.message == "PS1:-V1 and PS2:-V1 are one point"


def test_two_screws_make_the_points_that_one_screw_makes(tmp_path: Path) -> None:
    # The same rows from only the first + and - screws make the same points.
    text = GOOD["a wire from each screw"]
    _, built = build_any(tmp_path, text)
    plain = text.replace('PS1["+V2"]', 'PS1["+V1"]').replace('PS1["-V2"]', 'PS1["-V1"]')
    _, other = build_any(tmp_path, plain)
    assert points(built) == points(other)
    assert codes(built) == codes(other) == []


@pytest.mark.parametrize("name", MISTAKES)
def test_a_short_through_the_join_is_still_found(tmp_path: Path, name: str) -> None:
    text, code, line, message, caret = MISTAKES[name]
    path, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [(code, line)]
    finding = found(built.findings, code, path, line)
    assert finding.message == message
    assert caret_text(finding) == caret


@pytest.mark.parametrize("name", [*GOOD, *MISTAKES])
def test_the_lock_changes_nothing(tmp_path: Path, name: str) -> None:
    path, first = build_any(tmp_path, {**GOOD, **MISTAKE_TEXTS}[name])
    write_any_lock(first)
    again = ferrule.build(ferrule.record(path))
    assert wires(again) == wires(first)
    assert codes(again) == codes(first)


# A supply that may be grounded, and one whose second - screw is a plain pin that a `Joins` puts on
# the output.
GROUNDABLE = SUPPLY.replace("class Psp(Device):\n", "class Psp(Device):\n    groundable = True\n")
PLAIN = GROUNDABLE.replace('neg2 = Source("-V2", minus=True)', 'neg2 = Pin("-V2")').replace(
    "import Joins", "import Joins, Pin"
)
# The .pin() and the row of each way to ground a - screw.
GROUND = {
    "a .pin()": ('\nPS1.pin("-V2", PE)', ""),
    "a row": ("", '\nwith power(PS1["-V2"]): feed(PE)'),
    "a .pin() on each screw": ('\nPS1.pin("-V1", PE).pin("-V2", PE)', ""),
}
GROUNDED_TEXTS = {
    f"{way}, {kind}": panel(
        f'PE = Rail.earth("PE")\n{supply}\n{R1}{pinned}',
        FEED + 'with power(PS1["+V1"], ret=PS1["-V1"]): load(R1)' + row,
    )
    for way, (pinned, row) in GROUND.items()
    for kind, supply in {"a Source": GROUNDABLE, "a Pin": PLAIN}.items()
}


@pytest.mark.parametrize("name", GROUNDED_TEXTS)
def test_a_second_minus_screw_can_be_grounded(tmp_path: Path, name: str) -> None:
    _, built = build_text(tmp_path, GROUNDED_TEXTS[name], "panel.py")
    # The note names the output. A screw that is a Source part is an output of its own.
    way, kind = name.rsplit(", ", 1)
    output = "PS1:-V2" if kind == "a Source" and way != "a .pin() on each screw" else "PS1:-V1"
    assert {(f.code, f.message) for f in built.findings} == {
        ("earth-bond", f"{output} is bonded to PE")
    }
