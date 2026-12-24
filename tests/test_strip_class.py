"""A mistake that only a declared strip or cable can show is one finding, at the class that makes it.

The text names the class and no strip, whatever the number and the order of the
strips. A strip whose call gives groups, a part or a color has findings of its
own, which name its tag.
test_class_findings.py has the mistakes that the class statement shows.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_all, caret_text
from test_class_findings import CABLE, HEAD, drawing, left
from test_fitting import line_of
from test_part_class import shared_file
from test_ret import messages

import ferrule

# A strip that you buy whole, with four terminals, and terminal blocks with one level and three.
# No class of terminals in any test has the number of the strip, because that would be a warning.
CARD = 'class Card(Strip):\n    part = "WHOLE-4"\n    maker = "Acme"\n    A = Terminals(4)\n'
BLOCKS = (
    'class ONE(Terminals):\n    part = "X-1"\n    levels = 1\n'
    'class THREE(Terminals):\n    part = "X-3"\n    levels = 3\n    colors = {"red": "X-3R"}\n'
)
STRIPS = """\
{classes}
with Location("Main"):
{strips}
"""


def strips(classes: str, *calls: str) -> str:
    """Return a drawing with *classes* that declares each strip of *calls*."""
    lines = "\n".join(f"    {call}" for call in calls)
    return HEAD + STRIPS.replace("{classes}", classes).replace("{strips}", lines)


def coded(built: ferrule.BuiltProject) -> list[tuple[str, str]]:
    """Return the messages of the findings about classes and strips."""
    codes = ("strip-item", "strip-color", "name-colon", "part-class", "cable-cores")
    return [found for found in messages(built) if found[0] in codes]


SOCKET = "takes a plug on each terminal, and the groups put terminals 1, 2, 3, 4 in bank Q"
LEVELS = "Card takes a plug, and its blocks have levels"
# Each case: the classes, the start of the line with the mistake, the text that the caret
# marks, and the message.
ONCE = {
    "a face that names a terminal it lacks": (
        CARD + '    p = Attach("1", "9", kind="k")',
        "    p = ",
        "p",
        "the face p of Card names 9, and Card has no terminal marked 9",
    ),
    "a face with an object": (
        CARD + '    p = Attach("1", object(), kind="k")',
        "    p = ",
        "p",
        "the face p of Card names <object object>, and Card has no terminal marked <object object>",
    ),
    "a face with a blank text": (
        CARD + '    p = Attach("1", "", kind="k")',
        "    p = ",
        "p",
        'the face p of Card names "", and Card has no terminal marked ""',
    ),
    "a face that lists a terminal twice": (
        CARD + '    p = Attach("1", "1", kind="k")',
        "    p = ",
        "p",
        "the face p of Card lists 1 twice",
    ),
    "a face that is a plug": (
        CARD + '    p = Attach("1", "2", kind="k", plug=True)',
        "    p = ",
        "p",
        "Card.p has plug=True, and a face of a strip is a socket",
    ),
    "a face over levels": (
        'class Card(Strip):\n    A = Bank(4)\n    B = Bank(4, level=2)\n    p = Attach(kind="k")',
        "    B = ",
        "level=2",
        LEVELS,
    ),
    "a face over a part with levels": (
        BLOCKS + 'class Card(Strip):\n    part = THREE\n    A = Bank(4)\n    p = Attach(kind="k")',
        "    A = ",
        "Bank(4)",
        LEVELS,
    ),
    "a bank over the terminals of the part": (
        CARD.replace("Card", "Base")
        + '    p = Attach(kind="k")\nclass Card(Base):\n    Q = Bank(4)',
        "    Q = ",
        "Bank(4)",
        f"Card {SOCKET}",
    ),
    "two markings with one name": (
        'class Card(Strip):\n    T = Terminals(["BU/W", "BU_W"])',
        "    T = ",
        'Terminals(["BU/W", "BU_W"])',
        "BU/W and BU_W would both be Card.BU_W",
    ),
    "a marking with the name of a bank": (
        'class Card(Strip):\n    A_1 = Bank(4)\n    T = Terminals(["A/1"])',
        "    T = ",
        'Terminals(["A/1"])',
        "A_1 and A/1 would both be Card.A_1",
    ),
    "a marking twice": (
        "class Card(Strip):\n    T = Terminals([1, 1])",
        "    T = ",
        "Terminals([1, 1])",
        "two terminals are marked 1",
    ),
    "a marking twice and in a bank": (
        "class Card(Strip):\n    A = Bank(4)\n    T = Terminals([1, 1])",
        "    T = ",
        "Terminals([1, 1])",
        "two terminals are marked 1",
    ),
    "a part with a count": (
        "class Card(Strip):\n    part = Terminals(4)\n    A = Bank(4)",
        "    part = ",
        "part",
        "a group can't be called 'part'",
    ),
    "a color that is a group": (
        "class Card(Strip):\n    color = Bank(4)\n    A = Bank(4)",
        "    color = ",
        "color",
        "a group can't be called 'color'",
    ),
    "a name that a strip has": (
        "class Card(Strip):\n    where = Bank(4)",
        "    where = ",
        "where",
        "a group can't be called 'where'",
    ),
    "a colon": (
        'class Card(Strip):\n    T = Terminals([1, "BU:WH"])',
        "    T = ",
        '"BU:WH"',
        "the lock and the wire list print this terminal as <tag>:BU:WH",
    ),
    "a colon in a bank": (
        'class Card(Strip):\n    T = Bank(["BU:WH"] * 2)',
        "    T = ",
        '"BU:WH"',
        "the lock and the wire list print this terminal as <tag>:BU:WH",
    ),
    "a group that the source doesn't show": (
        "class Card(Strip):\n    A, T = Bank(4), Terminals([9, 9])",
        "class Card",
        None,
        "T: two terminals are marked 9",
    ),
}
# The strips of a drawing. The second strip of the last two is of a subclass.
ORDERS = {
    "one": ('S1 = Card("S1")',),
    "three": ('S1 = Card("S1")', 'S2 = Card("S2")', 'S3 = Card("S3")'),
    "a subclass": ('S1 = Card("S1")', 'S2 = Aaa("S2")'),
    "a subclass first": ('S1 = Aaa("S1")', 'S2 = Card("S2")'),
}


@pytest.mark.parametrize("calls", ORDERS.values(), ids=list(ORDERS))
@pytest.mark.parametrize("case", ONCE.values(), ids=list(ONCE))
def test_a_mistake_in_a_strip_class_is_one_finding_at_the_class(
    tmp_path: Path, case: tuple[str, str, str | None, str], calls: tuple[str, ...]
) -> None:
    classes, line, caret, message = case
    text = strips(f"{classes}\nclass Aaa(Card): pass", *calls)
    _, built = build_all(tmp_path, text)
    assert [found[1] for found in coded(built)] == [message]
    (finding,) = [f for f in built.findings if f.message == message]
    assert finding.where.line == line_of(text, line)
    assert caret is None or caret_text(finding) == caret
    said = finding.message + finding.hint
    assert not any(name in said for name in ("S1", "S2", "S3", "Aaa", "0x"))


@pytest.mark.parametrize("name", ["a face that names a terminal it lacks", "a colon"])
def test_a_shared_file_of_strip_classes_has_the_finding_in_each_recording(
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
) -> None:
    folder = tmp_path_factory.mktemp("shared")
    shared_file(folder, monkeypatch, "strip_classes", HEAD + ONCE[name][0])
    text = strips("from strip_classes import Card", *ORDERS["three"])
    first, second = (build_all(tmp_path, text)[1] for _ in range(2))
    assert [found[1] for found in coded(first)] == [ONCE[name][3]]
    assert list(map(str, second.findings)) == list(map(str, first.findings))


@pytest.mark.parametrize("used", ["Card", "Sub"])
def test_a_colon_in_the_cores_of_a_class_is_one_warning_at_the_class(
    tmp_path: Path, used: str
) -> None:
    classes = 'class Card(Cable):\n    cores = (1, "BU:WH")\nclass Sub(Card): pass'
    text = HEAD + CABLE.replace("{classes}", classes).replace("{used}", "Card", 1)
    _, built = build_all(tmp_path, text.replace("{used}", used))
    message = "the lock and the wire list print this core as <tag>:BU:WH"
    assert coded(built) == [("name-colon", message)]
    (finding,) = [f for f in built.findings if f.code == "name-colon"]
    assert finding.where.line == line_of(text, "    cores = ")
    assert caret_text(finding) == '"BU:WH"'


FACE = '    p = Attach("1", "4", kind="k")'
# Each case: the classes, a right strip, a wrong one, the start of the line with the finding, and
# the message. The class writes nothing wrong. An empty start is the line of the wrong strip.
DECLARED = {
    "terminals that a face of the class needs": (
        CARD + FACE,
        'S1 = Card("S1")',
        'S2 = Card("S2", A=Terminals([1, 2, 3, 5]))',
        "",
        "the face p of Card names 4, and S2 has no terminal marked 4",
    ),
    "levels under a face": (
        CARD + FACE,
        'S1 = Card("S1")',
        'S2 = Card("S2", A=Terminals(2), B=Terminals(2, level=2))',
        "",
        LEVELS,
    ),
    "a bank under a face": (
        CARD + FACE,
        'S1 = Card("S1")',
        'S2 = Card("S2", Q=Bank(4))',
        "",
        f"Card {SOCKET}",
    ),
    "a marking of the class": (
        "class Card(Strip):\n    A = Terminals([3])",
        'S1 = Card("S1")',
        'S2 = Card("S2", Q=Bank(4))',
        "    A = ",
        "two terminals are marked 3",
    ),
    "a name of the class": (
        'class Card(Strip):\n    A = Terminals(["BU/W"])',
        'S1 = Card("S1")',
        'S2 = Card("S2", Q=Terminals(["BU_W"]))',
        "",
        "BU/W and BU_W would both be S2.BU_W",
    ),
    "a part with too few levels": (
        BLOCKS + "class Card(Strip):\n    A = Bank(4)\n    B = Bank(4, level=2)",
        'S1 = Card("S1", part=THREE)',
        'S2 = Card("S2", part=ONE)',
        "    B = ",
        "level=2, but ONE has 1 level",
    ),
    "a part without the color": (
        BLOCKS + 'class Card(Strip):\n    color = "red"\n    A = Bank(4)',
        'S1 = Card("S1", part=THREE)',
        'S2 = Card("S2", part=ONE)',
        "    color = ",
        'ONE does not come in "red"',
    ),
    "a bank that a comb of the class needs": (
        "class Card(Strip):\n    A = Bank(3)\n    J = Comb()\n    B = Bank(3)",
        'S1 = Card("S1")',
        'S2 = Card("S2", B=Terminals(3))',
        "    J = ",
        "a Comb() with no bank on one side",
    ),
}


@pytest.mark.parametrize("turned", [False, True])
@pytest.mark.parametrize("case", DECLARED.values(), ids=list(DECLARED))
def test_a_mistake_in_a_declaration_is_one_finding(
    tmp_path: Path, case: tuple[str, str, str, str, str], turned: bool
) -> None:
    classes, right, wrong, line, message = case
    text = strips(classes, *((wrong, right) if turned else (right, wrong)))
    _, built = build_all(tmp_path, text)
    assert [found[1] for found in coded(built)] == [message]
    (finding,) = [f for f in built.findings if f.message == message]
    assert finding.where.line == line_of(text, line or f"    {wrong}")
    _, built = build_all(tmp_path, strips(classes, right))
    assert coded(built) == []


LEVELED = "class Card(Strip):\n    A = Bank(4)\n    B = Bank(4, level=2)\n"
INIT = "    def __init__(self, tag):\n        super().__init__(tag, T=Terminals({}))"
# Each case: the classes, the calls, and the start of the line and the message of each finding.
# A call that gives groups, a part or a color has findings of its own, which name its tag, also
# when the class is wrong.
GIVEN: dict[str, tuple[str, tuple[str, ...], list[tuple[str, str]]]] = {
    "a face that two of three calls don't fill": (
        'class Card(Strip):\n    p = Attach("1", kind="k")',
        (
            'S1 = Card("S1", T=Terminals([2]))',
            'S2 = Card("S2", T=Terminals([3]))',
            'S3 = Card("S3", T=Terminals([1]))',
        ),
        [
            ("    S1 = ", "the face p of Card names 1, and S1 has no terminal marked 1"),
            ("    S2 = ", "the face p of Card names 1, and S2 has no terminal marked 1"),
        ],
    ),
    "a face of two terminals that the calls don't fill": (
        'class Card(Strip):\n    p = Attach("1", "2", kind="k")',
        ('S1 = Card("S1", T=Terminals([2]))', 'S2 = Card("S2", T=Terminals([3, 2]))'),
        [
            ("    S1 = ", "the face p of Card names 1, and S1 has no terminal marked 1"),
            ("    S2 = ", "the face p of Card names 1, and S2 has no terminal marked 1"),
        ],
    ),
    "a face of a class above that two of three classes don't fill": (
        'class Base(Strip):\n    p = Attach("4", kind="k")\nclass C1(Base): A = Terminals(2)\n'
        "class C2(Base): A = Terminals(3)\nclass C3(Base): A = Terminals(4)",
        ('S1 = C1("S1")', 'S2 = C2("S2")', 'S3 = C3("S3")', 'S4 = C1("S4")'),
        [
            ("    p = ", "the face p of Base names 4, and C1 has no terminal marked 4"),
            ("    p = ", "the face p of Base names 4, and C2 has no terminal marked 4"),
        ],
    ),
    "a wrong face with the groups in the calls": (
        'class Card(Strip):\n    p = Attach("1", "", kind="k")',
        ('S1 = Card("S1", T=Terminals(4))', 'S2 = Card("S2", T=Terminals(4))'),
        [
            ("    S1 = ", 'the face p of Card names "", and S1 has no terminal marked ""'),
            ("    S2 = ", 'the face p of Card names "", and S2 has no terminal marked ""'),
        ],
    ),
    "a wrong face with the groups in __init__": (
        'class Card(Strip):\n    p = Attach("1", "", kind="k")\n' + INIT.format("4"),
        ('S1 = Card("S1")', 'S2 = Card("S2")'),
        [
            ("        super()", 'the face p of Card names "", and S1 has no terminal marked ""'),
            ("        super()", 'the face p of Card names "", and S2 has no terminal marked ""'),
        ],
    ),
    "a wrong group in __init__": (
        "class Card(Strip):\n" + INIT.format("[1, 1]"),
        ('S1 = Card("S1")', 'S2 = Card("S2")'),
        [("        super()", "T: two terminals are marked 1")],
    ),
    "a wrong face and a number that the calls replace": (
        'class Card(Strip):\n    A = 5\n    p = Attach("1", "9", kind="k")',
        ('S1 = Card("S1", A=Terminals(4))', 'S2 = Card("S2", A=Terminals(5))'),
        [
            ("    S1 = ", "the face p of Card names 9, and S1 has no terminal marked 9"),
            ("    S2 = ", "the face p of Card names 9, and S2 has no terminal marked 9"),
        ],
    ),
    "a wrong face and a call that lacks one more terminal": (
        CARD + '    p = Attach("4", "9", kind="k")',
        ('S1 = Card("S1", A=Terminals([1, 2, 3, 5]))', 'S2 = Card("S2")'),
        [
            (
                "    S1 = ",
                "the face p of Card names 4 and 9, and S1 has no terminals marked 4 and 9",
            ),
            ("    p = ", "the face p of Card names 9, and Card has no terminal marked 9"),
        ],
    ),
    "a wrong face in a mixin of two classes": (
        'class M:\n    p = Attach("9", kind="k")\nclass Card(M, Strip): A = Terminals(4)\n'
        "class Dard(M, Strip): A = Terminals(4)",
        ('S1 = Card("S1")', 'S2 = Dard("S2")', 'S3 = Card("S3")'),
        [
            ("    p = ", "the face p of M names 9, and Card has no terminal marked 9"),
            ("    p = ", "the face p of M names 9, and Dard has no terminal marked 9"),
        ],
    ),
    "a terminal twice in a face": (
        CARD + '    p = Attach("1", "1", kind="k")',
        ('S1 = Card("S1", A=Terminals(4))', 'S2 = Card("S2")'),
        [
            ("    S1 = ", "the face p of Card lists 1 twice"),
            ("    p = ", "the face p of Card lists 1 twice"),
        ],
    ),
    "a wrong face with the part in the calls": (
        BLOCKS + 'class Card(Strip):\n    A = Terminals(4)\n    p = Attach("9", kind="k")',
        ('S1 = Card("S1", part=ONE)', 'S2 = Card("S2", part=ONE)'),
        [
            ("    p = ", "the face p of Card names 9, and S1 has no terminal marked 9"),
            ("    p = ", "the face p of Card names 9, and S2 has no terminal marked 9"),
        ],
    ),
    "one value too many in a bank and in its part": (
        BLOCKS,
        ('S1 = Strip("S1", P=Bank(ONE(4, "gray", 7), 7))',),
        [("    S1 = ", "7 is one value too many")] * 2,
    ),
    "a wrong group in a class with a hook on its attributes": (
        "class Card(Strip):\n    T = Terminals([1, 1])\n"
        "    def __init__(self, tag, x):\n        self.x = x\n        super().__init__(tag)\n"
        "    def __setattr__(self, name, value):\n"
        '        if name != "x" and self.x < 0: raise ValueError(name)\n'
        "        object.__setattr__(self, name, value)",
        ('S1 = Card("S1", 3)', 'S2 = Card("S2", 4)'),
        [("    T = ", "two terminals are marked 1")],
    ),
    "another number of wires than the part in the calls": (
        BLOCKS.replace("levels = 1", "wires = 2") + "class Card(Strip):\n    P = Bank(4, wires=3)",
        ('S1 = Card("S1", part=ONE)', 'S2 = Card("S2", part=ONE)'),
        [("    P = ", "wires=3, but ONE states 2")],
    ),
    "a level that the part in the calls doesn't have": (
        BLOCKS + "class Card(Strip):\n    P = Bank(4, level=3)",
        ('S1 = Card("S1", part=ONE)', 'S2 = Card("S2", part=ONE)'),
        [("    P = ", "level=3, but ONE has 1 level")],
    ),
    "a color that the part in the calls doesn't have": (
        BLOCKS + 'class Card(Strip):\n    color = "red"\n    P = Bank(4)',
        ('S1 = Card("S1", part=ONE)', 'S2 = Card("S2", part=ONE)'),
        [("    color = ", 'ONE does not come in "red"')],
    ),
    "a group called part under the part in the calls": (
        BLOCKS + "class Card(Strip):\n    part = Terminals(4)\n    A = Bank(4)",
        ('S1 = Card("S1", part=ONE)', 'S2 = Card("S2")'),
        [("    part = Terminals", "a group can't be called 'part'")],
    ),
    "a face under levels of a right class above": (
        LEVELED + 'class Sub(Card): q = Attach(kind="k")',
        ('S1 = Card("S1")', 'S2 = Sub("S2")', 'S3 = Sub("S3")'),
        [("class Sub", "Sub takes a plug, and its blocks have levels")],
    ),
    "a face under levels of a right class above, with groups in the call": (
        LEVELED + 'class Sub(Card): q = Attach(kind="k")',
        ('S1 = Card("S1")', 'S2 = Sub("S2", A=Terminals(4), B=Terminals(4, level=2))'),
        [("    S2 = ", "Sub takes a plug, and its blocks have levels")],
    ),
    "a face and a group under levels of a right class above": (
        LEVELED + 'class Sub(Card):\n    C = Bank(2)\n    q = Attach(kind="k")',
        ('S1 = Card("S1")', 'S2 = Sub("S2")'),
        [("    q = ", "Sub takes a plug, and its blocks have levels")],
    ),
    "levels under a face of a right class above": (
        CARD + FACE + "\nclass Sub(Card):\n    B = Terminals(2)\n    C = Terminals(2, level=2)",
        ('S1 = Card("S1")', 'S2 = Sub("S2")'),
        [("    C = ", "Sub takes a plug, and its blocks have levels")],
    ),
    "a face of a mixin on levels of a right class above": (
        'class M:\n    q = Attach(kind="k")\n' + LEVELED + "class Sub(M, Card): pass",
        ('S1 = Card("S1")', 'S2 = Sub("S2")'),
        [("class Sub", "Sub takes a plug, and its blocks have levels")],
    ),
    "a part with levels under a face of a right class above": (
        BLOCKS + 'class Card(Strip):\n    A = Bank(4)\n    q = Attach(kind="k")\n'
        "class Sub(Card):\n    part = THREE",
        ('S1 = Card("S1")', 'S2 = Sub("S2")'),
        [("    part = THREE", "Sub takes a plug, and its blocks have levels")],
    ),
    "levels in a class above and a part with levels": (
        BLOCKS + LEVELED + '    q = Attach(kind="k")\nclass Sub(Card):\n    part = THREE',
        ('S1 = Card("S1")', 'S2 = Sub("S2")'),
        [("    B = ", "Card takes a plug, and its blocks have levels")],
    ),
    "a plug under a right class above": (
        "class Card(Strip):\n    A = Bank(4)\nclass Sub(Card):\n"
        '    q = Attach("1", kind="k", plug=True)',
        ('S1 = Card("S1")', 'S2 = Sub("S2")'),
        [("    q = ", "Sub.q has plug=True, and a face of a strip is a socket")],
    ),
    "a part number over the color of a right class above": (
        BLOCKS + 'class Card(Strip):\n    color = "red"\n    A = Terminals(4)\n'
        'class Sub(Card):\n    part = "WHOLE-4"\n    maker = "Acme"',
        ('S1 = Card("S1", part=THREE)', 'S2 = Sub("S2")'),
        [("    color = ", "Sub is one part that you buy whole")],
    ),
    "a color in a mixin of a part": (
        'class M:\n    color = "red"\n' + CARD.replace("(Strip)", "(M, Strip)"),
        ('S1 = Card("S1")', 'S2 = Card("S2")'),
        [("    color = ", "Card is one part that you buy whole")],
    ),
}


@pytest.mark.parametrize("turned", [False, True])
@pytest.mark.parametrize("case", GIVEN.values(), ids=list(GIVEN))
def test_a_finding_names_the_class_or_the_strip_by_what_the_call_gives(
    tmp_path: Path,
    case: tuple[str, tuple[str, ...], list[tuple[str, str]]],
    turned: bool,
) -> None:
    classes, calls, expected = case
    text = strips(classes, *(reversed(calls) if turned else calls))
    _, built = build_all(tmp_path, text)
    codes = ("strip-item", "strip-color", "rating-differs")
    found = [(f.where.line, f.message) for f in built.findings if f.code in codes]
    assert sorted(found) == sorted((line_of(text, line), message) for line, message in expected)


def test_a_face_that_a_call_does_not_fill_shows_the_line_of_the_face_too(tmp_path: Path) -> None:
    text = strips(CARD + FACE, 'S1 = Card("S1", A=Terminals([1, 2, 3, 5]))')
    _, built = build_all(tmp_path, text)
    (finding,) = [f for f in built.findings if f.code == "strip-item"]
    lines = [frame.where.line for frame in finding.frames]
    assert lines == [line_of(text, "    S1 = "), line_of(text, "    p = ")]


LACKS = 'S1 = Card("S1", A=Terminals([1, 2, 3, 5]))'
# Each case: a class whose face `q` has no column in the source, a call, and the message.
UNPLACED = {
    "two faces in one assignment": (
        CARD + '    p, q = Attach("1", kind="k"), Attach("4", kind="j")',
        LACKS,
        "the face q of Card names 4, and S1 has no terminal marked 4",
    ),
    "a face from a loop": (
        CARD + '    for n in "q": locals()[n] = Attach("4", kind="j")',
        LACKS,
        "the face q of Card names 4, and S1 has no terminal marked 4",
    ),
    "a face of a type() class": (
        'Card = type("Card", (Strip,), {"A": Terminals(4), "q": Attach("4", kind="j")})',
        LACKS,
        "the face q of Card names 4, and S1 has no terminal marked 4",
    ),
    "a terminal twice": (
        CARD + '    p, q = Attach("1", kind="k"), Attach("4", "4", kind="j")',
        'S1 = Card("S1", A=Terminals(4))',
        "the face q of Card lists 4 twice",
    ),
    "a plug": (
        CARD + '    p, q = Attach("1", kind="k"), Attach("4", kind="j", plug=True)',
        'S1 = Card("S1", A=Terminals(4))',
        "Card.q has plug=True, and a face of a strip is a socket",
    ),
}


@pytest.mark.parametrize("case", UNPLACED.values(), ids=list(UNPLACED))
def test_a_face_with_no_column_keeps_the_message(
    tmp_path: Path, case: tuple[str, str, str]
) -> None:
    classes, call, message = case
    text = strips(classes, call)
    _, built = build_all(tmp_path, text)
    assert coded(built) == [("strip-item", message)]
    (finding,) = [f for f in built.findings if f.code == "strip-item"]
    assert finding.where.line == line_of(text, "    S1 = ")
    assert finding.render().count(message) == 1


def test_a_cable_class_runs_the_init_of_each_class_above_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    classes = (
        "class Above(Cable): cores = 2\nclass Other(Cable):\n    def __init__(self, tag, **k):\n"
        '        print("Other runs")\n        super().__init__(tag, **k)\n'
        "class Card(Above, Other): pass"
    )
    build_all(tmp_path, drawing("Cable", classes))
    assert capsys.readouterr().out == "Other runs\n" * 2


def test_a_call_that_replaces_a_wrong_group_has_no_finding(tmp_path: Path) -> None:
    classes = "class Card(Strip):\n    A = Bank(0)\n    T = Terminals(2)"
    _, built = build_all(tmp_path, strips(classes, 'S1 = Card("S1", A=Bank(4))'))
    assert coded(built) == []


def test_an_unknown_name_in_a_group_of_a_class_above_is_its_finding_only(tmp_path: Path) -> None:
    classes = (
        'with Location("Q"): H0 = PilotLight("H0").spare()\n'
        + CARD.replace("Card", "Base").replace("Terminals(4)", "Terminals(H0.nope)")
        + FACE
        + "\nclass Card(Base):\n    B = Terminals(3)"
    )
    _, built = build_all(tmp_path, strips(classes, *ORDERS["three"]))
    assert ("unknown-part", "PilotLight has no part 'nope'") in messages(built)
    message = "the face p of Base names 4, and Card has no terminal marked 4"
    assert coded(built) == [("strip-item", message)]


# Each case: a class of terminals that is right, and how many wires its terminals accept.
RATED = {
    "every rating in a mixin": (
        'class M:\n    part = "X-1"\n    wires = 4\nclass Card(M, Terminals): pass',
        4,
    ),
    "one rating in a mixin": (
        'class M:\n    wires = 4\nclass Card(M, Terminals):\n    part = "X-1"',
        4,
    ),
    "a rating that the body states again": (
        'class M:\n    wires = 4\nclass Card(M, Terminals):\n    part = "X-1"\n    wires = 3',
        3,
    ),
    "a mixin above the class above": (
        'class M:\n    wires = 4\nclass Base(M, Terminals):\n    part = "X-1"\n'
        "class Card(Base): pass",
        4,
    ),
    "a mixin after Terminals whose rating the body states": (
        'class M:\n    wires = 4\nclass Card(Terminals, M):\n    part = "X-1"\n    wires = 3',
        3,
    ),
    "a dataclass with slots": (
        '@dataclass(frozen=True, slots=True)\nclass Card(Terminals):\n    part = "X-1"\n'
        "    wires = 4",
        4,
    ),
    "a class below one with slots": (
        '@dataclass(frozen=True, slots=True)\nclass Base(Terminals):\n    part = "X-1"\n'
        "    wires = 4\nclass Card(Base): pass",
        4,
    ),
}


@pytest.mark.parametrize("case", RATED.values(), ids=list(RATED))
def test_a_mixin_and_slots_keep_the_ratings_of_terminals(
    tmp_path: Path, case: tuple[str, int]
) -> None:
    classes, wires = case
    text = strips(classes, 'S1 = Strip("S1", A=Bank(Card(4)), B=Terminals(Card(2)))')
    _, built = build_all(tmp_path, text)
    assert coded(built) == []
    parts = [terminal.terminal_part for terminal in built.strips[0].terminals]
    assert [(p.part, p.generic, p.wires) for p in parts if p] == [("X-1", "Terminals", wires)] * 6


# Each case: a wrong class of terminals, the text that the caret marks, the message, the hint.
UNRATED = {
    "a mixin after Terminals": (
        'class M:\n    part = "X-1"\n    wires = 4\nclass Card(Terminals, M): pass',
        "Card",
        "Card doesn't get the wires of M, which stands after Terminals",
        "write M first: class Card(M, Terminals)",
    ),
    "a wrong rating in a mixin": (
        'class M:\n    wires = 0\nclass Card(M, Terminals):\n    part = "X-1"',
        "wires",
        "0 is not a whole number above 0",
        "write a whole number above 0, such as wires = 2",
    ),
    "a wrong rating under slots": (
        '@dataclass(frozen=True, slots=True)\nclass Card(Terminals):\n    part = "X-1"\n'
        "    wires = 0",
        "wires",
        "0 is not a whole number above 0",
        "write a whole number above 0, such as wires = 2",
    ),
}


@pytest.mark.parametrize("case", UNRATED.values(), ids=list(UNRATED))
def test_a_rating_that_terminals_can_not_have_is_one_finding(
    tmp_path: Path, case: tuple[str, str, str, str]
) -> None:
    classes, caret, message, hint = case
    _, built = build_all(tmp_path, drawing("Terminals", classes))
    assert messages(built) == [("part-class", message)]
    (finding,) = built.findings
    assert (caret_text(finding), finding.hint) == (caret, hint)
    assert left(built) == []


@pytest.mark.parametrize("given", ["Card(H0.nope)", "Card(4, H0.nope)", "Card(4), H0.nope"])
def test_a_class_with_slots_can_hold_an_unknown_name(tmp_path: Path, given: str) -> None:
    classes = (
        'with Location("Q"): H0 = PilotLight("H0").spare()\n'
        '@dataclass(frozen=True, slots=True)\nclass Card(Terminals):\n    part = "X-1"'
    )
    _, built = build_all(tmp_path, strips(classes, f'S1 = Strip("S1", A=Bank({given}))'))
    assert messages(built) == [("unknown-part", "PilotLight has no part 'nope'")]
