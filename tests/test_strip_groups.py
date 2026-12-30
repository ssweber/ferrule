"""The groups of a strip: names, levels, colors, classes and stops."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, assert_type

import pytest
from test_build import caret_text

import ferrule
from ferrule.bom import bom
from ferrule.built import BuiltProject
from ferrule.device import Ref
from ferrule.findings import Finding
from ferrule.hardware.automationdirect import KN_T12, KN_TL14
from ferrule.lock import new_chains, new_numbers, new_terminals
from ferrule.markings import TerminalRef
from ferrule.strips import Bank, Strip, Terminals
from ferrule.terminallist import terminal_list

SENSORS = """\
class Sensors(Strip):
    part = KN_TL14
    P = Bank(4, level=1)
    N = Bank(4, level=2)
    S = Terminals(4, level=3)
"""


def build(tmp_path: Path, decl: str, row: str = "load(R1)", cls: str = "") -> BuiltProject:
    """Build a drawing that declares *decl* after the classes *cls*, with one *row* from P."""
    text = (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        "from ferrule.hardware.automationdirect import *\n"
        f"{cls}"
        'MAIN = Location("Main")\n'
        'P, N = Rail.supply("P", "N")\n'
        "with MAIN:\n"
        '    R1 = ControlRelay("R1").pin(Return, N).spare("contact")\n'
        f"    {decl}\n"
        'with Sheet("S"):\n'
        f"    with power(P):\n        {row}\n"
    )
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


# A bar that must be cut, and a pin or a feed with no row, are not what these tests are about.
OTHERS = {"bar-cut", "unconnected-pin", "not-started"}


def mistakes(built: BuiltProject) -> list[Finding]:
    return [f for f in built.findings if f.level != "info" and f.code not in OTHERS]


def marks(built: BuiltProject) -> list[tuple[str, int, int]]:
    (strip,) = built.strips
    return [(t.marking, t.position, t.level) for t in strip.terminals]


# ── mistakes ────────────────────────────────────────────────────────────

BOTH = "write {0}Bank({1}) for terminals that are jumpered together, or {0}Terminals({1}) for separate ones"
BOTTOM = "level 1 is the bottom, nearest the DIN rail"
UNNAMED = 'write each group as a keyword, whose name says what the group is for: Strip("X1", {})'
KN_COLORS = '"gray", "blue", "brown", "black", "green", "orange", "red", "yellow", "white"'

MISTAKES = {
    "a wrong word for part": (
        "prt=KN_T12, P=Bank(6)",
        "prt",
        "a strip has no prt=",
        "write part=KN_T12",
    ),
    "a misspelled color": (
        'part=KN_T12, colour="red", P=Bank(6)',
        "colour",
        "a strip has no colour=",
        'write color="red"',
    ),
    "a bare number": ("P=6", "6", "6 is not a group of terminals", BOTH.format("P=", "6")),
    "a bare list": (
        "P=[1, 'A']",
        "[1, 'A']",
        "[1, 'A'] is not a group of terminals",
        BOTH.format("P=", "[1, 'A']"),
    ),
    "a part with no kind": (
        "P=KN_T12(6)",
        "KN_T12(6)",
        "KN_T12(...) names a part, not whether its terminals are joined",
        BOTH.format("P=", "KN_T12(6)"),
    ),
    "a part class with no kind": (
        "P=KN_T12",
        "KN_T12",
        "KN_T12 says neither how many terminals, nor whether they are joined",
        BOTH.format("P=", "KN_T12(10)"),
    ),
    "a part with no count": (
        "P=Bank(KN_T12)",
        "KN_T12",
        "KN_T12 with no count",
        "write how many: P=Bank(KN_T12(10))",
    ),
    "a kind with no call": (
        "P=Bank",
        "Bank",
        "Bank is not a group of terminals",
        "write a group, such as P=Bank(6), P=Terminals(10) or P=Comb()",
    ),
    "an old list": (
        "[Bank(6), Terminals(2)]",
        "[Bank(6), Terminals(2)]",
        "a group with no name",
        UNNAMED.format("P=Bank(6), T=Terminals(2)"),
    ),
    "an old list with names": (
        '[Bank("P", 6), Comb(), Bank("N", KN_T12(4)), KN_T12(8)]',
        '[Bank("P", 6), Comb(), Bank("N", KN_T12(4)), KN_T12(8)]',
        "a group with no name",
        UNNAMED.format("P=Bank(6), J=Comb(), N=Bank(KN_T12(4)), T=Terminals(KN_T12(8))"),
    ),
    "a group with no name": (
        "Bank(6), T=Terminals(2)",
        "Bank(6)",
        "a group with no name",
        UNNAMED.format("P=Bank(6)"),
    ),
    "three groups with no name": (
        "Bank(6), Terminals(10), Comb()",
        "Bank(6)",
        "a group with no name",
        UNNAMED.format("P=Bank(6), T=Terminals(10), J=Comb()"),
    ),
    "a part with no keyword": (
        "KN_T12, P=Bank(6)",
        "KN_T12",
        "KN_T12 with no keyword",
        "write part=KN_T12",
    ),
    "a name in the group": (
        'P=Bank("P", 6)',
        '"P"',
        '"P" in Bank(...) is a name, and the group has the name P',
        "write P=Bank(6)",
    ),
    "a color on a bank": (
        'P=Bank(2, "red")',
        '"red"',
        '"red" is the color of a part, and Bank(...) is no part',
        'write the color on the part, such as P=Bank(MyBlock(2, "red")), or write color="red" on '
        "the strip, beside its part",
    ),
    "a color on a bank by name": (
        'P=Bank(KN_T12(2), color="red")',
        'color="red"',
        '"red" is the color of a part, and Bank(...) is no part',
        'write the color on the part, such as P=Bank(KN_T12(2, "red")), or write color="red" on '
        "the strip, beside its part",
    ),
    "a wrong word of a group": (
        "P=Bank(2, wire=4)",
        "wire=4",
        "Bank(...) takes no wire=",
        "write wires=4",
    ),
    "an unknown word of a group": (
        "P=Bank(2, foo=4)",
        "foo=4",
        "Bank(...) takes no foo=",
        "remove foo=",
    ),
    "a value too many": (
        'P=Bank(KN_T12(2, "red", 5))',
        "5",
        "5 is one value too many",
        'write how many terminals and a color, such as KN_T12(6, "red")',
    ),
    "a value in a comb": (
        'P=Bank(2), J=Comb("x"), N=Bank(2)',
        '"x"',
        '"x" in a Comb()',
        "write only its level, such as J=Comb(level=2)",
    ),
    "a bank with no size": (
        "P=Bank()",
        "Bank()",
        "Bank() does not say how many terminals",
        "write how many, such as P=Bank(6)",
    ),
    "a part with an empty call": (
        "P=Bank(KN_T12())",
        "KN_T12()",
        "KN_T12() does not say how many terminals",
        "write how many: P=Bank(KN_T12(10))",
    ),
    "a bank in a bank": (
        "P=Bank(Bank(2))",
        "Bank(Bank(2))",
        "Bank(2) inside another call",
        "write P=Bank(2)",
    ),
    "a bank in separate terminals": (
        "T=Terminals(Bank(2))",
        "Terminals(Bank(2))",
        "Bank(2) inside another call",
        BOTH.format("T=", "2"),
    ),
    "a name in the group and a part with no count": (
        'P=Bank("P", KN_T12)',
        '"P"',
        '"P" in Bank(...) is a name, and the group has the name P',
        "write P=Bank(KN_T12(10))",
    ),
    "a part in a part": (
        "P=Bank(KN_T12(KN_T12(2)))",
        "Bank(KN_T12(KN_T12(2)))",
        "KN_T12(2) inside another call",
        "write P=Bank(KN_T12(2))",
    ),
    "a part with no groups": (
        "part=KN_T12",
        "KN_T12",
        "KN_T12 with no terminals",
        "say how many there are, such as T=Terminals(10)",
    ),
    "a part as text": (
        'part="KN-T12", P=Bank(3)',
        '"KN-T12"',
        '"KN-T12" is text, not a part class of terminals',
        "write the part class of the blocks, with no quotes: part=KN_T12",
    ),
    "a part that is a number": (
        "part=5, P=Bank(3)",
        "5",
        "5 is not a part class of terminals",
        "write the part class of the blocks, such as part=MyBlock",
    ),
    "a part that is the base class": (
        "part=Terminals, P=Bank(3)",
        "Terminals",
        "Terminals states no part number",
        "write a part class, which is a subclass of Terminals that states its part number: "
        "part=MyBlock",
    ),
    "a wrong level beside a comb": (
        "part=KN_TL14, P=Bank(3), J=Comb(), Q=Bank(3, level=5)",
        "level=5",
        "level=5, but KN_TL14 has 3 levels",
        f"write a level from 1 to 3; {BOTTOM}",
    ),
    "one part missing on two levels": (
        "P=Bank(KN_TL14(3)), N=Bank(3, level=2), S=Terminals(3, level=3)",
        "Bank(3, level=2)",
        "block 1 is a block with no part here, and a gray KN-TL14 in P",
        "the levels at one position are one block, so give the groups one part and one color, with "
        "part and color on the strip",
    ),
    "plain blocks before blocks with levels": (
        "A=Terminals(KN_T12(2)), P=Bank(KN_TL14(3)), N=Bank(KN_TL14(3), level=2)",
        "Bank(KN_TL14(3), level=2)",
        "block 1 is a gray KN-TL14 here, and a gray KN-T12 in A",
        "write A after the groups of the blocks with more levels, because each level counts its "
        "positions from 1",
    ),
    "a counted marking that a list writes": (
        'part=KN_TL14, S=Terminals(["1.1"], level=2), P=Bank(2)',
        'Terminals(["1.1"], level=2)',
        "two terminals are marked 1.1",
        "give each terminal and bank its own marking. A marking may repeat only inside one bank, "
        "and counted terminals are numbered by place on the strip",
    ),
    "the other spelling of gray": (
        'P=Bank(KN_T12(6, "grey"))',
        '"grey"',
        'KN_T12 does not come in "grey"',
        f"write one of its colors: {KN_COLORS}",
    ),
    "a group called pin": (
        "pin=Bank(6)",
        "pin",
        "a group can't be called 'pin'",
        "give the group another name, because .pin() is a verb of the language",
    ),
    "a group called spare": (
        "spare=Bank(6)",
        "spare",
        "a group can't be called 'spare'",
        "give the group another name, because .spare() is a verb of the language",
    ),
    "a group called tag": (
        "tag=Bank(6)",
        "tag",
        "a group can't be called 'tag'",
        "give the group another name, because .tag means something else on X1",
    ),
    "a group called part": (
        "part=Bank(6)",
        "part",
        "a group can't be called 'part'",
        "give the group another name, because part is about the whole strip",
    ),
    "a level past the part": (
        "P=Bank(KN_TL14(6), level=4)",
        "level=4",
        "level=4, but KN_TL14 has 3 levels",
        f"write a level from 1 to 3; {BOTTOM}",
    ),
    "a level on a part with one": (
        "part=KN_T12, P=Bank(6, level=2)",
        "level=2",
        "level=2, but KN_T12 has 1 level",
        "remove level=, or use a part with more levels",
    ),
    "a level below 1": (
        "P=Bank(6, level=0)",
        "level=0",
        "level=0 is not a level",
        f"write a whole number; {BOTTOM}",
    ),
    "a level that is a set": (
        "P=Bank(6, level={MAIN, 'Field'})",
        "level={MAIN, 'Field'}",
        "level={'Field', Location('Main')} is not a level",
        f"write a whole number; {BOTTOM}",
    ),
    "a level on the strip": (
        "level=2, P=Bank(6)",
        "level",
        "level= goes on a group, not on the strip",
        "write it on the group that it is about: P=Bank(6, level=2)",
    ),
    "a level on the part": (
        "P=Bank(KN_TL14(6, level=2))",
        "level=2",
        "level=2 on the part inside the group",
        "write it on the Bank: P=Bank(KN_TL14(...), level=2)",
    ),
    "a stop that is no bool": (
        "P=Bank(6, stop_after=1)",
        "stop_after=1",
        "stop_after=1 is not True or False",
        "write stop_after=True for an end stop after the group",
    ),
    "a part with a count": (
        "part=KN_T12(6), P=Bank(6)",
        "KN_T12(6)",
        "KN_T12(6) is not a part class of terminals",
        "write the class with no count: part=KN_T12",
    ),
    "a maker in the call": (
        'maker="Shop", P=Bank(6)',
        "maker",
        "a strip has no maker=",
        "state maker in a part class, beside the part number",
    ),
    "two parts on one block": (
        "P=Bank(KN_TL14(4)), S=Bank(4, level=2)",
        "Bank(4, level=2)",
        "block 1 is a block with no part here, and a gray KN-TL14 in P",
        "the levels at one position are one block, so give the groups one part and one color, with "
        "part and color on the strip",
    ),
    "a comb between two levels": (
        "part=KN_TL14, P=Bank(4), J=Comb(), N=Bank(4, level=2)",
        "Comb()",
        "a Comb() with no bank on one side on level 1",
        "put it between two Bank() groups of one level",
    ),
    "a color that the part lacks": (
        'P=Bank(KN_T12(6, "pink"))',
        '"pink"',
        'KN_T12 does not come in "pink"',
        f"write one of its colors: {KN_COLORS}",
    ),
    "a color of a part with no table": (
        'part=KN_TL14, color="red", P=Bank(6)',
        '"red"',
        'KN_TL14 does not come in "red"',
        "leave the color out for a gray block, or add the color and its order number to a colors "
        "table in KN_TL14, from the part's sheet",
    ),
    "a color with no part": (
        'color="red", P=Bank(6)',
        '"red"',
        "a color, and the strip states no part",
        "state the part too, such as part=MyBlock, or write the color on a part: "
        'P=Bank(MyBlock(6, "red"))',
    ),
    "a color on plain terminals": (
        'part=KN_T12, T=Terminals(6, "red")',
        '"red"',
        '"red" is the color of a part, and Terminals(...) is no part',
        'write the color on the part, such as T=Terminals(MyBlock(6, "red")), or write '
        'color="red" on the strip, beside its part',
    ),
}

# The mistakes about a color that the part does not have. Their code is strip-color.
COLORS = {
    "the other spelling of gray",
    "a color that the part lacks",
    "a color of a part with no table",
    "a color with no part",
}


@pytest.mark.parametrize("name", MISTAKES)
def test_a_mistake_in_a_call_is_one_finding(tmp_path: Path, name: str) -> None:
    groups, caret, label, hint = MISTAKES[name]
    (finding,) = mistakes(build(tmp_path, f'X1 = Strip("X1", {groups})'))
    assert finding.code == ("strip-color" if name in COLORS else "strip-item")
    assert finding.level == "error"
    assert (caret_text(finding), finding.frames[0].label, finding.hint) == (caret, label, hint)


@pytest.mark.parametrize(
    ("body", "line", "caret", "label", "hint"),
    [
        (
            "COUNT = 6",
            5,
            "6",
            "6 is not a group of terminals",
            BOTH.format("COUNT = ", "6")
            + ". Start the name of a value that is no group with an underscore: _COUNT",
        ),
        (
            "maker = Bank(2)",
            5,
            "maker",
            "a group can't be called 'maker'",
            "give the group another name, because .maker means something else on A",
        ),
        (
            "_stated = Bank(2)",
            5,
            "_stated",
            "a group can't be called '_stated'",
            "give the group a short Python name, such as P=Bank(6) or V24=Terminals(1)",
        ),
        (
            "part = KN_T12\n    P = Bank(2)\n    part = KN_T12",
            7,
            "part",
            "a second part",
            "keep one part, because Python reads only the last one",
        ),
        (
            "spare = Bank(6)",
            5,
            "spare",
            "a group can't be called 'spare'",
            "give the group another name, because .spare() is a verb of the language",
        ),
        (
            "_P = Bank(6)",
            5,
            "_P",
            "a group can't be called '_P'",
            "give the group a short Python name, such as P=Bank(6) or V24=Terminals(1)",
        ),
        (
            "part = KN_TL14\n    P = Bank(6, level=4)",
            6,
            "level=4",
            "level=4, but KN_TL14 has 3 levels",
            f"write a level from 1 to 3; {BOTTOM}",
        ),
        (
            'part = KN_T12\n    colour = "red"\n    P = Bank(6)',
            6,
            "colour",
            "a strip has no colour=",
            'write color = "red"',
        ),
        (
            "P = Bank(6)\n    P = Terminals(6)",
            6,
            "P",
            "a second group called P",
            "give each group of the class its own name",
        ),
    ],
)
def test_a_mistake_in_a_class_is_one_finding_in_its_body(
    tmp_path: Path, body: str, line: int, caret: str, label: str, hint: str
) -> None:
    # Two strips of the class repeat the mistake, and the build reports it once.
    cls = f"class A(Strip):\n    {body}\n"
    (finding,) = mistakes(build(tmp_path, 'X1, X2 = A("X1"), A("X2")', cls=cls))
    assert (finding.code, finding.where.line) == ("strip-item", line)
    assert (caret_text(finding), finding.frames[0].label, finding.hint) == (caret, label, hint)


def test_a_group_of_the_class_can_not_be_dropped(tmp_path: Path) -> None:
    cls = "class A(Strip):\n    P = Bank(2)\n    N = Bank(2)\nclass B(A):\n    N = None\n"
    for decl, line in (('X1 = B("X1")', 8), ('X1 = A("X1", N=None)', 13)):
        (finding,) = mistakes(build(tmp_path, decl, cls=cls))
        assert (finding.where.line, caret_text(finding)) == (line, "None")
        assert finding.frames[0].label == "N is a group of the class, and None does not remove it"
        assert finding.hint == ("take N out of the class, and write it in each strip that has it")


@pytest.mark.parametrize(
    ("cls", "caret", "label", "hint"),
    [
        (
            "class M:\n    Q = Bank(2)\nclass A(M, Strip):\n    N = Bank(2)\n",
            "Q",
            "M is no subclass of Strip, and it writes the group Q",
            "write Q in the body of A, which is a subclass of Strip",
        ),
        (
            "class A(Strip):\n    N = Bank(2)\nA.Q = Bank(2)\n",
            None,
            "Q is set on A after its class statement",
            "write Q in the body of the class, or in the call",
        ),
    ],
)
def test_a_group_that_no_strip_class_writes(
    tmp_path: Path, cls: str, caret: str | None, label: str, hint: str
) -> None:
    # The row that names the group adds no finding.
    (finding,) = mistakes(build(tmp_path, 'X1 = A("X1")', "feed(X1.Q)", cls))
    assert finding.code == "strip-item"
    assert (finding.problem or finding.frames[0].label, finding.hint) == (label, hint)
    # A line outside the class body has no caret, and the frame is at the class.
    assert caret is None or caret_text(finding) == caret


def test_a_part_class_with_no_number_is_one_finding(tmp_path: Path) -> None:
    cls = "class Foo(Terminals):\n    pass\n"
    decl = 'X1 = Strip("X1", part=Foo, P=Bank(Foo(3)), N=Bank(Foo(3)))'
    (finding,) = mistakes(build(tmp_path, decl, cls=cls))
    assert finding.frames[0].label == "Foo states no part number"


def test_a_level_over_an_empty_one_warns(tmp_path: Path) -> None:
    (finding,) = mistakes(build(tmp_path, 'X1 = Strip("X1", P=Bank(2), S=Bank(2, level=99))'))
    assert (finding.code, finding.level, caret_text(finding)) == (
        "strip-item",
        "warning",
        "level=99",
    )
    assert finding.frames[0].label == "level=99, and no group is on level 98"
    # A part says how many levels its block has, so a level with no group is then no surprise.
    stated = 'X1 = Strip("X1", part=KN_TL14, P=Bank(2), S=Bank(2, level=3))'
    assert mistakes(build(tmp_path, stated)) == []


def test_a_strip_with_no_groups_and_no_part_is_allowed(tmp_path: Path) -> None:
    assert mistakes(build(tmp_path, 'X1 = Strip("X1")')) == []


def test_a_row_on_a_strip_with_a_wrong_group_adds_no_finding(tmp_path: Path) -> None:
    built = build(tmp_path, 'X1 = Strip("X1", P=6)', "feed(X1.P)")
    assert [f.code for f in mistakes(built)] == ["strip-item"]


# ── names ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("row", "label", "hint"),
    [
        ("feed(TB.T)", "TB.T is a group of separate terminals", "name one of them: TB[7] to TB[9]"),
        ('feed(TB["V"])', 'TB["V"] is the name of a group', "write TB.V"),
        (
            'feed(TB["T"])',
            'TB["T"] is a group of separate terminals',
            "name one of them: TB[7] to TB[9]",
        ),
        ("feed(TB.J)", "TB.J is a comb", "name one terminal or bank: TB.P, TB.N, TB[7] to TB[10]"),
    ],
)
def test_the_name_of_a_group_that_is_no_bank(
    tmp_path: Path, row: str, label: str, hint: str
) -> None:
    decl = 'TB = Strip("TB", P=Bank(3), J=Comb(), N=Bank(3), T=Terminals(3), V=Terminals(1))'
    (finding,) = mistakes(build(tmp_path, decl, row))
    assert (finding.code, finding.frames[0].label, finding.hint) == ("unknown-part", label, hint)


ONE = [
    # What the strip declares, after which classes, and the number of its terminal V.
    ('TB = Strip("TB", V=Terminals(1), N=Bank(2))', "", "TB[1]"),
    ('TB = Strip("TB", N=Bank(2), V=Terminals(["24V"]))', "", 'TB["24V"]'),
    ('TB = Strip("TB", N=Bank(2), V=Terminals(KN_T12(1)))', "", "TB[3]"),
    ('TB = One("TB")', "class One(Strip):\n    N = Bank(2)\n    V = Terminals(1)\n", "TB[3]"),
    ('TB = Strip("TB", part=KN_TL14, N=Bank(2), V=Terminals(1, level=3))', "", 'TB["1.3"]'),
    ('TB = ZL_RTB20("TB", A=Terminals(19), V=Terminals(1))', "", "TB[20]"),
]
PLACES = {
    "wire": "with wire({}): load(R1)",
    "feed": "feed({})",
    "power": "feed({0})\n    with power({0}): load(R1)",
    "or": "with wire(Or({}, {})): load(R1)",
    "ret": "with power(P, ret={}): load(R2)",
}


@pytest.mark.parametrize("row", PLACES)
@pytest.mark.parametrize(("decl", "cls", "number"), ONE)
def test_the_name_of_a_group_of_one_names_its_terminal(
    tmp_path: Path, decl: str, cls: str, number: str, row: str
) -> None:
    # Both spellings give the same wires, numbers, lists and lock (Sam).
    relay = '; R2 = ControlRelay("R2").spare("contact")'
    made = []
    for name in ("TB.V", number):
        built = build(tmp_path, decl + relay, PLACES[row].format(name, name), cls)
        made.append(
            (
                [(f.code, f.level) for f in built.findings],
                [(str(w.start), str(w.end), w.number) for w in built.wires],
                terminal_list(built),
                (new_numbers(built), new_chains(built), new_terminals(built)),
            )
        )
        assert "unknown-part" not in {f.code for f in built.findings}
    assert made[0] == made[1]
    assert any("TB:" in end for wire in made[0][1] for end in map(str, wire))


def test_pin_takes_the_name_of_a_group_of_one(tmp_path: Path) -> None:
    ends = []
    for name in ("TB.V", "TB[1]"):
        decl = (
            'TB = Strip("TB", V=Terminals(1)); '
            f'R2 = ControlRelay("R2").pin("A2", {name}).spare("contact")'
        )
        built = build(tmp_path, decl, "feed(TB[1])")
        assert "unknown-part" not in {f.code for f in built.findings}
        ends.append([(str(w.start), str(w.end), w.number) for w in built.wires])
    assert ends[0] == ends[1]
    assert any({"TB:1", "R2:A2"} == {start, end} for start, end, _ in ends[0])


@pytest.mark.parametrize(
    "other", ['X=Terminals(["V"])', 'X=Bank(["V", 9])'], ids=["a terminal", "a terminal in a bank"]
)
def test_a_group_of_one_with_the_marking_of_another_terminal(tmp_path: Path, other: str) -> None:
    # TB.V would be two terminals, and a row never picks one of them in silence.
    (finding,) = mistakes(
        build(tmp_path, f'TB = Strip("TB", V=Terminals(1), {other})', "feed(TB.V)")
    )
    assert (finding.code, caret_text(finding)) == ("strip-item", "V")
    assert finding.frames[0].label == "the group V and another terminal would both be TB.V"
    assert finding.hint == (
        "give the group V another name, or mark the terminal with something else"
    )


def test_two_markings_with_the_name_of_a_group_of_one_are_one_finding(tmp_path: Path) -> None:
    decl = 'TB = Strip("TB", A_B=Terminals(1), T=Terminals(["A/B", "A-B"]))'
    (finding,) = mistakes(build(tmp_path, decl))
    assert finding.frames[0].label == "A/B and A-B would both be TB.A_B"


@pytest.mark.parametrize(
    ("strip", "spare", "terminal"),
    [
        ("V=Terminals(1), T=Terminals(3)", "TB.V", "TB:1"),
        ('V=Terminals(["V"]), T=Terminals(3)', "TB.V", "TB:V"),
        ("part=KN_TL14, T=Terminals(3), V=Terminals(1, level=3)", "TB.V", "TB:1.3"),
    ],
)
def test_spare_takes_the_name_of_a_group_of_one(
    tmp_path: Path, strip: str, spare: str, terminal: str
) -> None:
    # A row starts from the marked terminal, which nothing feeds.
    decl = f'TB = Strip("TB", {strip}){{}}; R2 = ControlRelay("R2").spare("contact")'
    row = "with power(TB.V, ret=N): load(R2)"
    marked = build(tmp_path, decl.format(f"; TB.spare({spare})"), row)
    assert mistakes(marked) == []
    assert terminal in {str(w.start) for w in marked.wires}
    assert [f.code for f in mistakes(build(tmp_path, decl.format(""), row))] == ["not-fed"]


def test_spare_takes_no_name_of_a_group_as_text(tmp_path: Path) -> None:
    # Text is a marking, as it is in TB["V"].
    decl = 'TB = Strip("TB", V=Terminals(1)).spare("V")'
    (finding,) = mistakes(build(tmp_path, decl))
    assert (finding.code, finding.hint) == ("unknown-part", "write TB.V")


def test_a_finding_on_a_group_of_one_marks_its_name(tmp_path: Path) -> None:
    decl = 'TB = Strip("TB", V=Terminals(1))'
    (finding,) = mistakes(build(tmp_path, decl, "with power(TB.V): load(R1)"))
    assert (finding.code, caret_text(finding)) == ("not-fed", "TB.V")


def test_a_row_on_a_group_of_one_with_a_marking_twice_adds_no_finding(tmp_path: Path) -> None:
    decl = 'TB = Strip("TB", T=Terminals(3), V=Terminals([2]))'
    (finding,) = mistakes(build(tmp_path, decl, "feed(TB.V)"))
    assert finding.frames[0].label == "two terminals are marked 2"


def test_spare_hints_the_terminals_of_a_group(tmp_path: Path) -> None:
    decl = 'TB = Strip("TB", P=Bank(3), T=Terminals(3)).spare("T")'
    (finding,) = mistakes(build(tmp_path, decl))
    assert finding.frames[0].label == 'TB has no terminal marked "T"'
    assert finding.hint == "mark one terminal of the group: 4 to 6"


def test_a_group_may_have_the_name_of_its_terminal(tmp_path: Path) -> None:
    built = build(tmp_path, 'TB = Strip("TB", GND=Terminals(["GND"]))', "feed(TB.GND)")
    assert mistakes(built) == []


def test_two_banks_side_by_side_are_two_points(tmp_path: Path) -> None:
    decl = 'TB = Strip("TB", P=Bank(2), {}N=Bank(2))'
    for comb, count in (("", 2), ("J=Comb(), ", 1)):
        built = build(tmp_path, decl.format(comb), "feed(TB.P)")
        points = {t.point for t in built.strips[0].terminals}
        assert len(points) == count


# ── levels ──────────────────────────────────────────────────────────────


def test_each_level_counts_its_positions_from_1(tmp_path: Path) -> None:
    built = build(tmp_path, 'X1 = Sensors("X1")', 'feed(X1["2.3"])', SENSORS)
    assert mistakes(built) == []
    assert marks(built) == [(f"{n}.{lv}", n, lv) for lv in (1, 2, 3) for n in (1, 2, 3, 4)]
    assert ("X1", "2.3") in {(row[0], row[2]) for row in terminal_list(built)}
    assert ("P", "X1:2.3") in {(str(w.start), str(w.end)) for w in built.wires}


def test_a_shorter_level_leaves_its_last_positions_free(tmp_path: Path) -> None:
    decl = 'X1 = Strip("X1", part=KN_TL14, P=Bank(4), S=Terminals(2, level=3))'
    built = build(tmp_path, decl, 'feed(X1["2.3"])')
    assert mistakes(built) == []
    assert built.strips[0].stops == (0, 4)


def test_a_generic_strip_takes_levels(tmp_path: Path) -> None:
    decl = 'X1 = Strip("X1", P=Bank(2), A=Terminals(1, level=2), B=Terminals(1, level=2))'
    built = build(tmp_path, decl, 'feed(X1["2.2"])')
    assert mistakes(built) == []
    assert marks(built) == [("1.1", 1, 1), ("2.1", 2, 1), ("1.2", 1, 2), ("2.2", 2, 2)]
    # Two blocks, whatever their levels.
    assert [line[4] for line in bom(built) if line[1] == "Strip"] == ["2"]


def test_a_list_keeps_its_markings_on_a_level(tmp_path: Path) -> None:
    decl = 'X1 = Strip("X1", part=KN_TL14, P=Bank(2), S=Terminals(["A", 7], level=3))'
    built = build(tmp_path, decl, "feed(X1.A)")
    assert mistakes(built) == []
    assert marks(built)[2:] == [("A", 1, 3), ("7", 2, 3)]


@pytest.mark.parametrize(
    ("decl", "row", "label", "hint"),
    [
        (
            'X1 = Sensors("X1")',
            "feed(X1[2])",
            "X1 has 3 terminals at position 2",
            'write one level: X1["2.1"], X1["2.2"], X1["2.3"]',
        ),
        (
            'X1 = Sensors("X1")',
            "with wire(X1[2, 3]) as (A, B): pass",
            "X1 has 3 terminals at position 2",
            'write one level for each position: X1["2.1"], X1["2.2"], X1["2.3"]',
        ),
        (
            'X1 = Sensors("X1")',
            "feed(X1[9])",
            "X1 has no X1[9]",
            'name one terminal or bank: X1.P, X1.N, X1["1.3"] to X1["4.3"]',
        ),
        (
            'X1 = Sensors("X1").spare(3)',
            "load(R1)",
            "X1 has no terminal marked 3",
            'write one level: "3.1", "3.2", "3.3"',
        ),
    ],
)
def test_a_position_without_its_level(
    tmp_path: Path, decl: str, row: str, label: str, hint: str
) -> None:
    (finding,) = mistakes(build(tmp_path, decl, row, SENSORS))
    assert (finding.code, finding.frames[0].label, finding.hint) == ("unknown-part", label, hint)


def test_a_row_that_names_a_whole_strip_of_levels_lists_its_free_terminals(tmp_path: Path) -> None:
    # The hint lists the free terminals of every level, as a row names each one.
    decl = (
        'X1 = Strip("X1", part=KN_TL14, S=Terminals(2, level=2), P=Bank(1), T=Terminals(1), '
        "U=Terminals(1))"
    )
    (finding,) = mistakes(build(tmp_path, decl, "with wire(X1): load(R1)"))
    assert (finding.code, finding.hint) == (
        "bare-strip",
        'name a bank or a free terminal: X1.P, X1["1.2"], X1["2.2"], X1.T, X1.U',
    )
    (finding,) = mistakes(build(tmp_path, 'X1 = Sensors("X1")', "with wire(X1): load(R1)", SENSORS))
    assert finding.hint == (
        'name a bank or a free terminal: X1.P, X1.N, X1["1.3"], X1["2.3"], X1["3.3"], X1["4.3"]'
    )


# ── classes ─────────────────────────────────────────────────────────────


def test_a_subclass_and_a_call_add_groups_and_replace_them(tmp_path: Path) -> None:
    cls = (
        SENSORS + "class More(Sensors):\n    E = Terminals(1, level=1)\n    N = Bank(2, level=2)\n"
    )
    decl = 'X1 = More("X1", S=Terminals(1, level=3), F=Terminals(1, level=3))'
    built = build(tmp_path, decl, 'feed(X1["5.1"])', cls)
    assert mistakes(built) == []
    levels = {lv: [m for m, _, at in marks(built) if at == lv] for lv in (1, 2, 3)}
    assert levels == {
        1: ["1.1", "2.1", "3.1", "4.1", "5.1"],
        2: ["1.2", "2.2"],
        3: ["1.3", "2.3"],
    }


def test_a_class_with_two_strip_parents_is_one_finding(tmp_path: Path) -> None:
    cls = (
        "class A(Strip):\n    P = Bank(2)\n"
        "class B(Strip):\n    T = Terminals(2)\n"
        "class C(A, B):\n    X = Terminals(1)\n"
    )
    built = build(tmp_path, 'X1, X2 = C("X1"), C("X2")', 'feed(X1["T"])', cls)
    (finding,) = mistakes(built)
    assert (finding.code, finding.level, finding.where.line) == ("strip-item", "error", 8)
    assert finding.problem == "C has 2 strip classes as parents: A and B"
    assert finding.hint == "write one class with all the groups: class C(Strip)"
    # A strip of a subclass has the same mistake, at the same class.
    (finding,) = mistakes(build(tmp_path, 'X1 = D("X1")', cls=f"{cls}class D(C):\n    pass\n"))
    assert finding.where.line == 8


def test_a_helper_class_beside_the_strip_class_is_no_second_parent(tmp_path: Path) -> None:
    cls = "class M:\n    _n = 2\nclass A(Strip):\n    P = Bank(2)\nclass B(A, M):\n    T = Terminals(1)\n"
    built = build(tmp_path, 'X1 = B("X1")', cls=cls)
    assert mistakes(built) == []
    assert len(marks(built)) == 3


def test_a_part_in_a_subclass_of_a_plain_class_keeps_the_groups(tmp_path: Path) -> None:
    family = "class A(Strip):\n    T = Terminals(20)\n    R = Terminals(KN_T12(2))\n"
    built = build(
        tmp_path, 'X1 = B("X1")', cls=family + "class B(A):\n    part = KN_T12\n    E = Bank(1)\n"
    )
    assert mistakes(built) == []
    assert blocks(built) == [("KN-T12", "23")]
    # A part that you buy whole, in a family of strips that share groups.
    family = "class A(Strip):\n    T = Terminals(20)\n"
    cls = family + 'class B(A):\n    part = "B-21"\n    maker = "Shop"\n    E = Terminals(1)\n'
    built = build(tmp_path, 'X1 = B("X1")', cls=cls)
    assert mistakes(built) == []
    assert len(marks(built)) == 21
    (finding,) = mistakes(build(tmp_path, 'X1 = B("X1", E=Terminals(2))', cls=cls))
    assert finding.frames[0].label == "B has 21 terminals, and the groups hold 2"


def test_a_third_class_warns(tmp_path: Path) -> None:
    cls = (
        "class A(Strip):\n    P = Bank(6)\n"
        "class B(A):\n    N = Bank(6)\n"
        "class C(B):\n    Q = Bank(6)\n"
    )
    assert mistakes(build(tmp_path, 'X1 = B("X1")', cls=cls)) == []
    (finding,) = mistakes(build(tmp_path, 'X1 = C("X1")', cls=cls))
    assert (finding.code, finding.level, finding.where.line) == ("strip-depth", "warning", 8)
    assert finding.problem == "A < B < C is three classes deep"


def test_a_part_bought_whole_takes_no_part(tmp_path: Path) -> None:
    (finding,) = mistakes(build(tmp_path, 'ZL1 = ZL_RTB20("ZL1", part=KN_T12)'))
    assert finding.frames[0].label == "ZL_RTB20 is one part that you buy whole"


MINE = "class Mine(ZL_RTB20):\n"
HELD = "mark each terminal of the part once, in order, or leave the groups out"


def strip_lines(built: BuiltProject) -> list[tuple[str, str]]:
    return [(line[0], line[4]) for line in bom(built) if line[1] == "Strip"]


def test_a_subclass_of_a_part_bought_whole_divides_its_terminals(tmp_path: Path) -> None:
    # The groups of a subclass replace those of the part, as the groups of a call do.
    in_class = build(
        tmp_path, 'X1 = Mine("X1")', cls=MINE + "    IN = Terminals(8)\n    OUT = Terminals(12)\n"
    )
    in_call = build(tmp_path, 'X1 = ZL_RTB20("X1", IN=Terminals(8), OUT=Terminals(12))')
    for built in (in_class, in_call):
        assert mistakes(built) == []
        assert [mark for mark, _, _ in marks(built)] == [str(n) for n in range(1, 21)]
        assert strip_lines(built) == [("ZL-RTB20", "1")]


def test_a_subclass_that_holds_another_number_of_terminals(tmp_path: Path) -> None:
    cls = MINE + "    Q = Terminals(2)\n"
    (finding,) = mistakes(build(tmp_path, 'X1, X2 = Mine("X1"), Mine("X2")', cls=cls))
    assert (finding.code, finding.level, finding.where.line) == ("strip-item", "error", 4)
    assert finding.problem == "ZL_RTB20 has 20 terminals, and the groups hold 2"
    assert finding.hint == HELD


def test_a_call_after_a_subclass_replaces_the_groups_again(tmp_path: Path) -> None:
    cls = MINE + "    IN = Terminals(8)\n    OUT = Terminals(12)\n"
    built = build(tmp_path, 'X1 = Mine("X1", A=Terminals(20))', cls=cls)
    assert mistakes(built) == []
    assert len(marks(built)) == 20


def test_a_subclass_with_its_own_part_is_a_new_part(tmp_path: Path) -> None:
    cls = MINE + '    part = "X-9"\n    maker = "Shop"\n    Q = Terminals(2)\n'
    built = build(tmp_path, 'X1 = Mine("X1")', cls=cls)
    assert mistakes(built) == []
    assert len(marks(built)) == 2
    assert strip_lines(built) == [("X-9", "1")]
    # A call of the new part is compared with its two terminals, not with the parent's 20.
    (finding,) = mistakes(build(tmp_path, 'X1 = Mine("X1", Q=Terminals(3))', cls=cls))
    assert finding.frames[0].label == "Mine has 2 terminals, and the groups hold 3"


def test_a_terminal_part_on_a_part_bought_whole(tmp_path: Path) -> None:
    (finding,) = mistakes(build(tmp_path, 'X1 = ZL_RTB20("X1", T=Terminals(KN_T12(20)))'))
    assert caret_text(finding) == "KN_T12(20)"
    assert finding.frames[0].label == "ZL_RTB20 is one part that you buy whole"
    assert finding.hint == ("write how many terminals the group has, with no part: T=Terminals(20)")


@pytest.mark.parametrize(
    ("body", "hint"),
    [
        ('part = "KN-T12"\n    T = Terminals(4)', "part = KN_T12"),
        (
            'part = "ZZ-1"\n    P = Bank(4)',
            "part = MyBlock. For a part that you buy whole, state its maker too",
        ),
        ('part = "ZZ-1"\n    maker = "Shop"\n    P = Bank(4)', None),
        ('part = "ZZ-1"\n    T = Terminals(4)', None),
    ],
)
def test_the_number_of_a_block_as_the_part_of_a_strip_warns(
    tmp_path: Path, body: str, hint: str | None
) -> None:
    found = mistakes(build(tmp_path, 'X1 = Mine("X1")', cls=f"class Mine(Strip):\n    {body}\n"))
    if hint is None:
        assert found == []
        return
    (finding,) = found
    assert (finding.code, finding.level, caret_text(finding)) == ("strip-item", "warning", "part")
    assert finding.frames[0].label == "text here says that you buy Mine whole, as one part"
    assert finding.hint == f"for a strip of blocks, write the part class: {hint}"


@pytest.mark.parametrize(
    ("body", "terminal", "first"),
    [
        # The card labels a module that nobody grouped.
        ("pass", "X1", "C2"),
        # Groups in a subclass are the user's, so the card's labels do not replace them.
        ("IN = Terminals(8)\n    OUT = Terminals(12)", "12", "1"),
        ('T = Terminals([f"M{n}" for n in range(1, 21)])', "M12", "M1"),
    ],
)
def test_a_module_mounted_with_its_card(
    tmp_path: Path, body: str, terminal: str, first: str
) -> None:
    # The row names the card's pin, and its wire lands on place 12 of the module.
    decl = 'PLC1 = C0_10DD2E_D("PLC1"); X1 = Mine("X1").mount([ZL_C0_CBL20(), PLC1])'
    built = build(tmp_path, decl, "sense(PLC1.x[1])", f"{MINE}    {body}\n")
    assert mistakes(built) == []
    assert ("P", f"X1:{terminal}") in {(str(w.start), str(w.end)) for w in built.wires}
    assert marks(built)[0][0] == first
    assert len(marks(built)) == 20


class Typed(Strip):
    part = KN_T12
    P = Bank(2)


if TYPE_CHECKING:
    # `make lint` checks these. A group of a class is a terminal, and a group of a call is any
    # named part of a device.
    def groups(of_class: Typed, of_call: Strip) -> None:
        assert_type(of_class.P, TerminalRef)
        assert_type(of_call.P, Ref)


# ── colors and the BOM ──────────────────────────────────────────────────


def blocks(built: BuiltProject) -> list[tuple[str, str]]:
    return [(line[0], line[4]) for line in bom(built) if line[1] == "Terminals"]


def test_the_bom_counts_blocks_by_color(tmp_path: Path) -> None:
    decl = (
        'X1 = Strip("X1", part=KN_T12, color="blue", A=Bank(2), B=Terminals(KN_T12(3, "red")), '
        'C=Terminals(KN_T12(1)), D=Terminals(KN_T12(1, "gray")))'
    )
    built = build(tmp_path, decl)
    assert mistakes(built) == []
    # The strip's color is for the groups that name no part, so C is gray.
    assert blocks(built) == [("KN-T12BLU-100", "2"), ("KN-T12RED-100", "3"), ("KN-T12", "2")]


def test_a_block_with_three_levels_is_one_piece(tmp_path: Path) -> None:
    built = build(tmp_path, 'X1 = Sensors("X1")', cls=SENSORS)
    assert blocks(built) == [("KN-TL14", "4")]
    assert [(bar.bank, bar.part) for bar in built.strips[0].bars] == [
        ("P", "KN-4JTL12"),
        ("N", "KN-4JTL12"),
    ]


def test_the_parts_state_their_sheets() -> None:
    # Page tTBL-3 of https://cdn.automationdirect.com/static/specs/konnectsinglereva.pdf, and
    # page tTBL-11 of https://cdn.automationdirect.com/static/specs/konnecttriple.pdf.
    single, triple = KN_T12._rated, KN_TL14._rated
    assert single is not None and triple is not None
    assert dict(single.colors)["green"] == "KN-T12GRN-100"
    assert (triple.part, triple.wires, triple.levels, triple.amps) == ("KN-TL14", 2, 3, 24.0)
    assert triple.colors == ()


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("colors = ['red']", "write a dict from each color to its order number"),
        ("colors = {1: 'X'}", "{1: 'X'} is not a dict from each color to its order number"),
        ("colors = {'red': ''}", "{'red': ''} is not a dict from each color to its order number"),
        ("color = 'red'", "write it where a strip uses the part"),
    ],
)
def test_a_wrong_color_table_raises_outside_a_recording(body: str, message: str) -> None:
    with pytest.raises(TypeError, match=message):
        exec(f"class X(Terminals):\n    part = 'X-1'\n    {body}\n", {"Terminals": Terminals})


# ── stops ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("decl", "stops"),
    [
        ('X1 = Strip("X1")', ()),
        ('X1 = Strip("X1", P=Bank(2), T=Terminals(3))', (0, 5)),
        ('X1 = Strip("X1", P=Bank(2, stop_after=True), J=Bank(1), T=Terminals(3))', (0, 2, 6)),
        ('ZL1 = ZL_RTB20("ZL1")', ()),
    ],
)
def test_a_strip_has_a_stop_at_each_end(tmp_path: Path, decl: str, stops: tuple[int, ...]) -> None:
    assert build(tmp_path, decl).strips[0].stops == stops
