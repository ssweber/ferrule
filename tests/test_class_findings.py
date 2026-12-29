"""A mistake in a user's class of a cable, a strip or terminals is one finding, and the rest builds.

test_part_class.py has the same tests for the classes of devices. Each case
here writes one class with one mistake, and two cables or two strips that use
it. A row names the first of them, and a second row has nothing to do with it.
The finding stands at the line of the mistake, with a caret and the text to
write. The build leaves out both cables or strips and the row that names one.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_all, caret_text
from test_fitting import line_of
from test_part_class import shared_file
from test_ret import messages

import ferrule
from ferrule.findings import PartError

HEAD = """\
from dataclasses import dataclass
from functools import cached_property
from types import MappingProxyType
from typing import ClassVar, Generic, TypeVar
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.parts import *
"""
CABLE = """\
{classes}
P, N = Rail.supply("P", neutral="N", volts="24vdc")
MAIN, FIELD = Location("Main"), Location("Field")
with MAIN: H1 = PilotLight("H1")
with FIELD: H2 = PilotLight("H2")
W1 = {used}("W1", ends=(MAIN, FIELD))
W2 = {used}("W2", ends=(MAIN, FIELD))
with Sheet("S"):
    with power(P, ret=N): load(H1)
    with power(P, ret=N), wire(W1[1]): load(H2)
"""
STRIP = """\
{classes}
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    H1 = PilotLight("H1")
    H2 = PilotLight("H2")
    S1 = {used}
    S2 = {again}
with Sheet("S"):
    with power(P, ret=N): load(H1)
    with power(P, ret=N), wire(S1.A): load(H2)
"""
# How a drawing uses the class `Card` of each kind.
USES = {
    "Cable": "Card",
    "Strip": 'Card("S1")',
    "Terminals": 'Strip("S1", A=Bank(Card(4)))',
}
# The start of a class of each kind that is right.
BODIES = {
    "Cable": "class Card(Cable):\n    _made = 1\n",
    "Strip": "class Card(Strip):\n    A = Bank(4)\n",
    "Terminals": 'class Card(Terminals):\n    part = "X-1"\n',
}


def drawing(kind: str, classes: str, called: str = "Card") -> str:
    """Return a drawing with *classes* that uses its class *called*, a class of *kind*."""
    used = USES[kind].replace("Card", called)
    text = CABLE if kind == "Cable" else STRIP.replace("{again}", used.replace("S1", "S2"))
    return HEAD + text.replace("{used}", used).replace("{classes}", classes)


def left(built: ferrule.BuiltProject) -> list[str]:
    """Return the tags of the cables and strips that the build has."""
    return [each.tag for each in (*built.cables, *built.strips)]


# Each case: a line of the class body, the text that the caret marks, the message, and the hint.
AWG = "write one size in AWG, such as"
COUNT = "is not a whole number above 0"
JUMPERS = "is not a dict from the number of poles of each bar, 2 or more, to its part number"
COLORS = "is not a dict from each color to its order number"
KINDS = 'write one of "plain", "fuse", "disconnect" or "ground", such as kind = "fuse"'
TEXT = "write it in quotes, such as"
CORES = "is not a number of cores or a list of them"
LIST_CORES = 'write how many cores the cable has, or list their markings: cores = ("BN", "BU")'
CORE_COLORS = "is not a list of colors"
LIST_COLORS = 'list one color for each core, such as colors = ["BK", "WH"]'
PLAIN = "write it as a plain class attribute, such as"
WHERE = "and write it where a strip uses the part"
WRONG = {
    "Cable": {
        "part = 5": ("part", "5 is not text", f'{TEXT} part = "5"'),
        'maker = " "': ("maker", "the text is blank", "write the maker, or leave maker out"),
        'part: str = "X"': ("part", "the annotation makes part a keyword", PLAIN),
        "cores = 0": ("cores", f"0 {CORES}", LIST_CORES),
        "cores = True": ("cores", f"True {CORES}", LIST_CORES),
        'cores = "BN"': ("cores", f"'BN' {CORES}", LIST_CORES),
        "cores = ()": ("cores", f"() {CORES}", LIST_CORES),
        'cores = {"BN": "BU"}': ("cores", f"{{'BN': 'BU'}} {CORES}", LIST_CORES),
        "cores = object()": ("cores", f"<object object> {CORES}", LIST_CORES),
        'cores = ("BN", "BN")': (
            "cores",
            "two cores are marked BN",
            "give each core its own marking",
        ),
        "cores = (1, 1.5)": ("cores", "1.5 is not a marking", "write a marking that has a dot"),
        "cores = (1, object())": (
            "cores",
            "<object object> is not a marking",
            "write each marking as a number or a string",
        ),
        'colors = "BK"': ("colors", f"'BK' {CORE_COLORS}", LIST_COLORS),
        "colors = ()": ("colors", f"() {CORE_COLORS}", LIST_COLORS),
        'colors = ["BK", 5]': ("colors", f"['BK', 5] {CORE_COLORS}", LIST_COLORS),
        'gauge = "17 AWG"': ("gauge", "'17 AWG' is not a wire size", AWG),
        "gauge = object()": ("gauge", "<object object> is not a wire size", AWG),
        'gauge: str = "18 AWG"': ("gauge", "the annotation makes gauge a keyword", PLAIN),
    },
    "Strip": {
        "maker = 5": ("maker", "5 is not text", f'{TEXT} maker = "5"'),
        'part = ""': ("part", "the text is blank", "write the part, or leave part out"),
        "catalog = object()": ("catalog", "<object object> is not text", TEXT),
    },
    "Terminals": {
        "maker = 5": ("maker", "5 is not text", f'{TEXT} maker = "5"'),
        "wires = 0": ("wires", f"0 {COUNT}", "write a whole number above 0, such as wires = 2"),
        "wires = True": ("wires", f"True {COUNT}", "write a whole number above 0"),
        "wires: int = 4": ("wires", "the annotation makes wires a keyword", f"{PLAIN} wires = 2"),
        "wires = property(lambda self: 4)": ("wires", f"<property object> {COUNT}", "write a"),
        "levels = 1.5": ("levels", f"1.5 {COUNT}", "write a whole number above 0"),
        'kind = "relay"': ("kind", "'relay' is not a kind of terminal", KINDS),
        "kind = []": ("kind", "[] is not a kind of terminal", KINDS),
        "amps = -1": ("amps", "-1 is not a number of amps above 0", "write a number of amps"),
        'amps = "20"': ("amps", "'20' is not a number of amps above 0", "write a number of amps"),
        "jumpers = [2, 3]": ("jumpers", f"[2, 3] {JUMPERS}", "write a dict from the number"),
        'jumpers = {2: "J2", 1: "J1"}': ("jumpers", f"{{1: 'J1'}} {JUMPERS}", "write a dict"),
        'jumpers = {2: ""}': ("jumpers", f"{{2: ''}} {JUMPERS}", "write a dict from the number"),
        'colors = ["red"]': ("colors", f"['red'] {COLORS}", "write a dict from each color"),
        'colors = {1: "X"}': ("colors", f"{{1: 'X'}} {COLORS}", "write a dict from each color"),
        'colors = {"red": object()}': ("colors", f"{{'red': <object object>}} {COLORS}", "write"),
        'color = "red"': (
            "color",
            "a part class does not state its color",
            f"remove color, {WHERE}",
        ),
        "size = 5": ("size", "a part class does not state its size", f"remove size, {WHERE}"),
        "size = property(lambda s: 7)": (
            "size",
            "a part class does not state its size",
            f"remove size, {WHERE}",
        ),
        "level = 2": ("level", "a part class does not state its level", f"remove level, {WHERE}"),
    },
}
CASES = [(kind, body) for kind, bodies in WRONG.items() for body in bodies]


@pytest.mark.parametrize(("kind", "body"), CASES)
def test_a_mistake_in_the_body_of_a_class_is_one_finding_and_the_rest_builds(
    tmp_path: Path, kind: str, body: str
) -> None:
    caret, message, hint = WRONG[kind][body]
    text = drawing(kind, f"{BODIES[kind]}    {body}")
    path, built = build_all(tmp_path, text)
    (finding,) = built.findings
    assert finding.code in ("part-class", "cable-cores")
    assert finding.message.startswith(message)
    assert str(finding.hint).startswith(hint)
    assert (Path(finding.where.file), finding.where.line) == (path, line_of(text, f"    {body}"))
    assert caret_text(finding) == caret
    assert left(built) == []
    assert "H1:X1" in [str(end) for wire in built.wires for end in (wire.start, wire.end)]


# Each case: a class, the text that the caret marks, the message, and the hint.
ON_LINE = {
    "a connector in quotes": (
        "Strip",
        'class Card(Strip, connector="M12_4"):\n    A = Bank(4)',
        'connector="M12_4"',
        "'M12_4' is not a connector",
        "give connector= a connector, such as M12_4, with no quotes",
    ),
    "a connector of one color": (
        "Strip",
        'M9 = Connector("M9", {1: "BN", 3: "BN"})\n'
        "class Card(Strip, connector=M9):\n    A = Bank(4)",
        'Connector("M9", {1: "BN", 3: "BN"})',
        "two pins have one color: 1 and 3 are BN",
        "give each pin its own color, because the color names the pin",
    ),
    "a misspelled connector": (
        "Strip",
        "class Card(Strip, conector=M12_4):\n    A = Bank(4)",
        "conector=M12_4",
        "conector is no keyword of the class line",
        "write it as connector=",
    ),
    "a group on the class line": (
        "Strip",
        "class Card(Strip, A=Bank(4)): pass",
        "A=Bank(4)",
        "A is no keyword of the class line",
        "write A = ... in the body of the class, or remove A=",
    ),
    "the cores on the class line": (
        "Cable",
        "class Card(Cable, cores=4): pass",
        "cores=4",
        "cores is no keyword of the class line",
        "write cores = ... in the body of the class, or remove cores=",
    ),
    "two keywords on the class line": (
        "Terminals",
        'class Card(Terminals, wires=4, amps=5):\n    part = "X-1"',
        "wires=4",
        "wires is no keyword of the class line",
        "write wires = ... in the body of the class, or remove wires=",
    ),
    "a rating with no part number": (
        "Terminals",
        "class Card(Terminals):\n    wires = 4",
        "wires",
        "the class states no part number, and a rating describes one part",
        'write part = "..." in the class too',
    ),
    "a rating of the part of a class above": (
        "Terminals",
        'class Base(Terminals):\n    part = "X-1"\nclass Card(Base):\n    wires = 4',
        "wires",
        "the class keeps the part number X-1, so it keeps that part's ratings too",
        "write the rating in the class that states the part number, or give this class a part "
        "number of its own",
    ),
    "a misspelled connector beside Generic": (
        "Strip",
        'T = TypeVar("T")\nclass Card(Strip, Generic[T], conector=M12_4):\n    A = Bank(4)',
        "conector=M12_4",
        "conector is no keyword of the class line",
        "write it as connector=",
    ),
    "a misspelled connector beside a mixin": (
        "Strip",
        "class Tagged:\n    def __init_subclass__(cls, color=0): pass\n"
        "class Card(Strip, Tagged, color=5, conector=M12_4):\n    A = Bank(4)",
        "conector=M12_4",
        "conector is no keyword of the class line",
        "write it as connector=",
    ),
    "a dict that @dataclass refuses": (
        "Terminals",
        '@dataclass(frozen=True)\nclass Card(Terminals):\n    part = "X-1"\n'
        '    jumpers: dict = {2: "J"}',
        "jumpers",
        "the annotation makes jumpers a keyword of the declaration",
        'write it as a plain class attribute, such as jumpers = {2: "KN-2J12", 10: "KN-10J12"}, '
        "with no annotation",
    ),
}


@pytest.mark.parametrize("case", ON_LINE.values(), ids=list(ON_LINE))
def test_a_mistake_in_a_class_statement_is_one_finding(
    tmp_path: Path, case: tuple[str, str, str, str, str]
) -> None:
    kind, classes, caret, message, hint = case
    _, built = build_all(tmp_path, drawing(kind, classes))
    assert messages(built) == [("part-class", message)]
    (finding,) = built.findings
    assert (caret_text(finding), str(finding.hint)) == (caret, hint)
    assert left(built) == []


# Each case: a class that is right.
RIGHT = {
    "a list of cores": ("Cable", "class Card(Cable):\n    cores = [1, 2]"),
    "a range of cores": ("Cable", "class Card(Cable):\n    cores = range(1, 5)"),
    "a subclass of tuple": (
        "Cable",
        "class Marks(tuple): pass\nclass Card(Cable):\n    cores = Marks((1, 2))",
    ),
    "a base class that a subclass completes": (
        "Cable",
        'class Base(Cable):\n    maker = "Acme"\n    gauge = "18 AWG"\n'
        'class Card(Base):\n    part = "C-4"\n    cores = 4',
    ),
    "a class that drops the cores": (
        "Cable",
        "class Base(Cable):\n    cores = 2\nclass Card(Base):\n    cores = 4",
    ),
    "a property": (
        "Cable",
        "class Card(Cable):\n    cores = 4\n    @property\n    def label(self): return self.tag",
    ),
    "cores with ClassVar": ("Cable", "class Card(Cable):\n    cores: ClassVar[int] = 4"),
    "a size with ClassVar": (
        "Cable",
        'class Card(Cable):\n    cores = 4\n    gauge: ClassVar[str] = "18 AWG"',
    ),
    "facts of a mixin": (
        "Cable",
        'class Acme:\n    maker = "Acme"\n    cores = 4\nclass Card(Acme, Cable): pass',
    ),
    "a mixin that reads the class line": (
        "Cable",
        "class Tagged:\n    def __init_subclass__(cls, **words): cls.words = words\n"
        "class Card(Cable, Tagged, color=5):\n    cores = 4",
    ),
    "a mixin that takes its keyword out of the class line": (
        "Cable",
        "class Tagged:\n    def __init_subclass__(cls, **words):\n"
        '        cls.rows = words.pop("rows")\n        super().__init_subclass__(**words)\n'
        "class Card(Cable, Tagged, rows=3):\n    cores = 4",
    ),
    "a mixin before the class": (
        "Strip",
        "class Tagged:\n    def __init_subclass__(cls, color=0, **more):\n"
        "        super().__init_subclass__(**more)\n"
        "class Card(Tagged, Strip, color=5, connector=M12_4):\n    A = Bank(4)",
    ),
    "a generic class": (
        "Strip",
        'T = TypeVar("T")\nclass Base(Strip, Generic[T]): pass\nclass Card(Base[int]):\n'
        "    A = Bank(4)",
    ),
    "a base strip with a connector": (
        "Strip",
        "class Base(Strip, connector=M12_4): pass\nclass Card(Base):\n    A = Bank(4)",
    ),
    "a strip with properties": (
        "Strip",
        "class Card(Strip):\n    A = Bank(4)\n    @property\n    def one(self): return 1\n"
        "    @cached_property\n    def two(self): return 2",
    ),
    "every rating": (
        "Terminals",
        'class Card(Terminals):\n    part = "X-1"\n    wires = 2\n    levels = 1\n'
        '    kind = "fuse"\n    amps = 7.5\n    jumpers = MappingProxyType({4: "J4", 2: "J2"})\n'
        '    colors = {"red": "X-1R"}',
    ),
    "ratings that state nothing": (
        "Terminals",
        'class Card(Terminals):\n    part = "X-1"\n    wires = None\n    amps = None\n'
        "    jumpers = {}\n    colors = {}",
    ),
    "a rating with ClassVar": (
        "Terminals",
        '@dataclass(frozen=True)\nclass Card(Terminals):\n    part: ClassVar[str] = "X-1"\n'
        '    jumpers: ClassVar[dict] = {2: "J2"}',
    ),
    "a variant with its own part number": (
        "Terminals",
        'class Base(Terminals):\n    part = "X-1"\n    wires = 1\n'
        'class Card(Base):\n    part = "X-2"\n    wires = 4',
    ),
    "a maker for a series": (
        "Terminals",
        'class Base(Terminals):\n    maker = "Acme"\nclass Card(Base):\n    part = "X-2"',
    ),
}


@pytest.mark.parametrize("case", RIGHT.values(), ids=list(RIGHT))
def test_a_right_class_is_no_finding(tmp_path: Path, case: tuple[str, str]) -> None:
    kind, classes = case
    _, built = build_all(tmp_path, drawing(kind, classes))
    assert [f for f in messages(built) if f[0] in ("part-class", "cable-cores", "strip-item")] == []
    assert len(left(built)) == 2


# One mistake of the body and one of the class line for each kind.
SHARED = [
    ("Cable", BODIES["Cable"] + "    part = 5"),
    ("Cable", 'class Card(Cable):\n    cores = ("BU/WH", "BU_WH")'),
    ("Cable", BODIES["Cable"] + '    gauge = "17 AWG"'),
    ("Strip", BODIES["Strip"] + "    maker = 5"),
    ("Strip", ON_LINE["a connector of one color"][1]),
    ("Strip", ON_LINE["a misspelled connector"][1]),
    ("Terminals", BODIES["Terminals"] + "    wires = 0"),
]


@pytest.mark.parametrize(("kind", "classes"), SHARED)
@pytest.mark.parametrize("used", ["Card", "Sub"])
def test_a_mistake_in_a_file_of_parts_is_a_finding_in_each_recording(
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    classes: str,
    used: str,
) -> None:
    # Python runs an imported file once, so in the second recording the class statement doesn't run.
    folder = tmp_path_factory.mktemp("shared")
    shared_file(folder, monkeypatch, "wrong_classes", HEAD + classes)
    below = "\nclass Sub(Card): pass" if used == "Sub" else ""
    text = drawing(kind, f"from wrong_classes import Card{below}", used)
    first, second = (build_all(tmp_path, text)[1] for _ in range(2))
    assert len(first.findings) == 1
    assert Path(first.findings[0].where.file).name == "wrong_classes.py"
    assert list(map(str, second.findings)) == list(map(str, first.findings))
    assert left(second) == []


@pytest.mark.parametrize(("kind", "classes"), SHARED)
@pytest.mark.parametrize("turned", [False, True])
def test_a_class_and_its_subclass_have_one_finding_whatever_the_order(
    tmp_path: Path, kind: str, classes: str, turned: bool
) -> None:
    text = drawing(kind, f"{classes}\nclass Sub(Card): pass")
    # One of the two cables or strips is of the subclass.
    lines = text.split("\n")
    at = next(n for n, line in enumerate(lines) if line.strip().startswith(("W1 =", "S1 =")))
    at += turned
    lines[at] = lines[at].replace("Card(", "Sub(")
    _, built = build_all(tmp_path, "\n".join(lines))
    (finding,) = built.findings
    assert "Sub" not in finding.message + str(finding.hint)
    assert left(built) == []


def test_a_wrong_class_of_terminals_leaves_out_only_the_strips_that_use_it(tmp_path: Path) -> None:
    classes = (
        "class Card(Terminals):\n    wires = 0\n"
        "class Fixed(Strip):\n    part = Card\n    A = Bank(4)\n"
        "class Replaced(Strip):\n    A = Bank(Card(4))"
    )
    text = drawing("Strip", classes)
    text = text.replace('S1 = Card("S1")', 'S1 = Fixed("S1")')
    text = text.replace('S2 = Card("S2")', 'S2 = Replaced("S2", A=Bank(4))')
    _, built = build_all(tmp_path, text)
    message = "the class states no part number, and a rating describes one part"
    assert [f for f in messages(built) if f[0] == "part-class"] == [("part-class", message)]
    assert left(built) == ["S2"]


@pytest.mark.parametrize(
    "written",
    ["part=Card, A=Bank(4)", "A=Bank(Card(4)), B=Bank(Card(2))", "A=Bank(Card)", "A=Card(4)"],
)
def test_a_wrong_class_of_terminals_is_one_finding_wherever_a_strip_names_it(
    tmp_path: Path, written: str
) -> None:
    text = drawing("Terminals", BODIES["Terminals"] + "    wires = 0")
    text = text.replace("A=Bank(Card(4))", written)
    _, built = build_all(tmp_path, text)
    assert messages(built) == [("part-class", f"0 {COUNT}")]
    assert left(built) == []


def test_a_mistake_in_a_class_that_nothing_uses_is_a_finding(tmp_path: Path) -> None:
    classes = "class Card(Cable):\n    cores = 4\nclass Unused(Cable):\n    cores = 0"
    _, built = build_all(tmp_path, drawing("Cable", classes))
    assert ("part-class", f"0 {CORES}") in messages(built)
    assert left(built) == ["W1", "W2"]


@pytest.mark.parametrize("kind", ["Cable", "Strip"])
def test_a_left_out_cable_or_strip_can_be_called_and_negated(tmp_path: Path, kind: str) -> None:
    text = drawing(kind, BODIES[kind] + "    maker = 5")
    name = "W1" if kind == "Cable" else "S1"
    text += f"    with power(P, ret=N), wire({name}('x')): load(H2)\n{name}('x')\n~{name}\n"
    _, built = build_all(tmp_path, text)
    assert messages(built) == [("part-class", "5 is not text")]


@pytest.mark.parametrize(
    ("kind", "body"),
    [
        ("Cable", "cores = H0.nope"),
        ("Cable", "cores = (1, H0.nope)"),
        ("Cable", "gauge = H0.nope"),
        ("Strip", "maker = H0.nope"),
        ("Terminals", "wires = H0.nope"),
    ],
)
def test_a_fact_that_names_an_unknown_part_is_only_the_finding_of_the_name(
    tmp_path: Path, kind: str, body: str
) -> None:
    lamp = 'with Location("Q"): H0 = PilotLight("H0").spare()\n'
    text = drawing(kind, f"{lamp}{BODIES[kind]}    {body}\nclass Sub(Card): pass")
    _, built = build_all(tmp_path, text)
    assert messages(built) == [("unknown-part", "PilotLight has no part 'nope'")]
    assert left(built) == []


def test_a_row_can_name_a_group_of_a_strip_whose_face_meets_levels(tmp_path: Path) -> None:
    classes = (
        "class Card(Strip):\n    A = Terminals(4, level=1)\n    B = Terminals(4, level=2)\n"
        '    p = Attach("1", "2", kind="k")'
    )
    _, built = build_all(tmp_path, drawing("Strip", classes))
    found = dict(messages(built))
    assert found["strip-item"] == "Card takes a plug, and its blocks have levels"
    assert found["unknown-part"] == "S1.A is a group of separate terminals"


def test_the_drawing_can_use_a_left_out_cable_without_a_second_finding(tmp_path: Path) -> None:
    text = drawing("Cable", BODIES["Cable"] + "    part = 5")
    text += 'W1.spare(2, note="cut")\nrepr(W1)\nstr(W1.BN)\n'
    _, built = build_all(tmp_path, text)
    assert messages(built) == [("part-class", "5 is not text")]


@pytest.mark.parametrize(
    ("kind", "error"),
    [
        ("Cable", "cores = nope"),
        ("Strip", "A = nope"),
        ("Terminals", "wires = nope"),
    ],
)
def test_a_python_error_in_a_class_body_stops_the_run(
    tmp_path: Path, kind: str, error: str
) -> None:
    with pytest.raises(NameError, match="nope"):
        build_all(tmp_path, drawing(kind, f"{BODIES[kind]}    {error}"))


def test_a_python_error_in_the_class_line_of_a_mixin_stops_the_run(tmp_path: Path) -> None:
    classes = (
        "class Tagged:\n    def __init_subclass__(cls, size): pass\n"
        "class Card(Cable, Tagged, sizes=5): pass"
    )
    with pytest.raises(TypeError, match="Tagged.__init_subclass__"):
        build_all(tmp_path, drawing("Cable", classes))


def test_outside_a_recording_a_mistake_in_a_class_raises() -> None:
    with pytest.raises(PartError, match=r"^Bad\.cores: 0 is not a number of cores"):

        class Bad(ferrule.Cable):
            cores = 0
