"""A mistake in a user's own part class is one finding, and the rest of the drawing builds.

Each case writes a class `Card` with one mistake, two devices of it, and a
relay that has nothing to do with it. The finding stands at the line of the
mistake, its caret marks the text to change, and its hint says what to write.
The build keeps the relay and its row. It leaves the devices of the class out
when their pins or their options can't be known.

test_joins.py has the cases of a `Joins`, a `Jumper`, a `Group` and a
`guards=` that names what the type doesn't have.

The class with the mistake reports it in each recording that uses the class or
a subclass of it. The text never depends on the order of the devices.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from refused import class_mistake, refused
from test_build import build_all, caret_text
from test_fitting import line_of
from test_ret import messages

import ferrule
from ferrule.device import Device
from ferrule.findings import PartError
from ferrule.parts import Contact, Load
from ferrule.record import record

HEAD = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import *
{classes}
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    H1 = PilotLight("H1")
    X1 = Card("X1")
    X2 = Card("X2")
with Sheet("S"):
    with power(P, ret=N): load(H1)
"""
CARD = """\
class Card(Device):
    coil = Load("A1", Return("A2"), symbol="coil")
    {body}
"""

ONE_COLOR = """\
from ferrule.parts import Connector
M9 = Connector("M9", {1: "BN", 2: "BN"})"""

# Each case: the class, the line of the finding, the text that the caret marks, the message, and
# the hint.
LEFT_OUT = {
    "no pin": (
        CARD.replace("{body}", "aux = Contact()"),
        "aux = Contact()",
        "Contact()",
        "the contact has no NO side and no NC side",
        'give one of them, or both, such as Contact(no=("13", "14"))',
    ),
    "a pole of three pins": (
        CARD.replace("{body}", 'main = Through("1", "2", "3")'),
        "main = Through",
        'Through("1", "2", "3")',
        '"1", "2", "3" can\'t be read as poles of two pins',
        'write one pole as two pins, "1", "2", or each pole as a pair, ("1", "2"), ("3", "4")',
    ),
    "a pin with two functions": (
        CARD.replace("{body}", 'ground = Earth("A2")'),
        "ground = Earth",
        '"A2"',
        "pin A2 has two functions: Earth and Return",
        "give pin A2 one function",
    ),
    "two defaults": (
        CARD.replace("{body}", 'a = Load("1", default=True)\n    b = Load("2", default=True)'),
        "b = Load",
        "default=True",
        "a and b are all marked default for load()",
        "write default=True on at most one of them",
    ),
    "terminals without a pin": (
        CARD.replace("{body}", 'terminals = ("A1",)'),
        "terminals = ",
        "terminals",
        "terminals does not list A2",
        'list every pin of Card in its terminals, also "A2"',
    ),
    "a define() that returns a number": (
        CARD.replace("{body}", 'def define(self): return {**super().define(), "x": 5}'),
        "def define",
        "define",
        "define() returns 5 for x, which declares nothing",
        "return a Part, a Pin, an Attach, a Jumper, a Joins, a Group or a Bus",
    ),
    "takes of no part": (
        CARD.replace("{body}", 'takes = {"va": ("draw", "coill")}'),
        "takes = ",
        '"coill"',
        "'va' names 'coill', which is not a part of Card",
        "use a part of Card: coil",
    ),
    "a part number that is no text": (
        CARD.replace("{body}", "part = 5"),
        "part = 5",
        "part",
        "5 is not text",
        'write it in quotes, such as part = "5"',
    ),
    "labels with an annotation": (
        "@dataclass(kw_only=True)\n" + CARD.replace("{body}", 'labels: dict = {"A1": "1"}'),
        "labels: dict",
        "labels",
        "the annotation makes labels a keyword of the declaration",
        'write it as a plain class attribute, such as labels = {"13": "1", "14": "2"}, '
        "with no annotation",
    ),
    "a class line over several lines": (
        "class Card(\n    Breaker,\n    poles=9,\n): pass",
        "    poles=9",
        "poles=9",
        "9 is not a value of poles",
        "write one of 1, 2 or 3, or a tuple of them",
    ),
    "an unknown option": (
        "class Card(Breaker, poless=1): pass",
        "class Card",
        "poless=1",
        "poless is not an option of Card",
        "use an option of Card: poles",
    ),
    "an option in the body": (
        "class Card(Breaker):\n    poles = 1",
        "    poles = 1",
        "poles",
        "poles is an option that Card inherits, and only its class line changes it",
        "write class Card(Breaker, poles=1), and remove poles = 1 from the body",
    ),
    "a connector of one color": (
        f"{ONE_COLOR}\nclass Card(Sensor, connector=M9): pass",
        "M9 = Connector",
        'Connector("M9", {1: "BN", 2: "BN"})',
        "two pins have one color: 1 and 2 are BN",
        "give each pin its own color, because the color names the pin",
    ),
    "a connector of one color in the declaration": (
        f"{ONE_COLOR}\ndef Card(tag): return Sensor(tag, connector=M9)",
        "M9 = Connector",
        'Connector("M9", {1: "BN", 2: "BN"})',
        "two pins have one color: 1 and 2 are BN",
        "give each pin its own color, because the color names the pin",
    ),
    "colors of another connector": (
        "class Card(Cordset, connector=M8_3):\n    colors = {1: 'BN', 2: 'WH'}",
        "    colors = ",
        "2",
        "M8_3 has no pin 2",
        "use the pins of M8_3: 1, 3, 4",
    ),
    "takes that @dataclass refuses": (
        "@dataclass(kw_only=True)\n"
        + CARD.replace("{body}", 'takes: dict = {"va": ("draw", "coil")}'),
        "takes: dict",
        "takes",
        "the annotation makes takes a keyword of the declaration",
        'write it as a plain class attribute, such as takes = {"va": ("draw", "coil")}, '
        "with no annotation",
    ),
    "terminals that @dataclass refuses": (
        "@dataclass(kw_only=True)\n"
        + CARD.replace("{body}", 'terminals: list[str] = ["A1", "A2"]'),
        "terminals: list",
        "terminals",
        "the annotation makes terminals a keyword of the declaration",
        'write it as a plain class attribute, such as terminals = ("A1", "A2"), with no annotation',
    ),
    "a part in a mixin": (
        'class M:\n    p = Load("1", "2")\nclass Card(M, Contactor): pass',
        "    p = Load",
        "p",
        "M is no subclass of Device, so Card has no part p",
        "write p in the body of Card",
    ),
    "a jumper in a mixin": (
        'class M:\n    j = Jumper("A1", "A2")\nclass Card(M, Contactor): pass',
        "    j = Jumper",
        "j",
        "M is no subclass of Device, so Card has no part j",
        "write j in the body of Card",
    ),
    "a part in a mixin of a generic class": (
        'from typing import Generic, TypeVar\nT = TypeVar("T")\n'
        'class M:\n    p = Load("1", "2")\nclass Card(M, Contactor, Generic[T]): pass',
        "    p = Load",
        "p",
        "M is no subclass of Device, so Card has no part p",
        "write p in the body of Card",
    ),
    "a part in a mixin of a dataclass": (
        'class M:\n    p = Load("1", "2")\n@dataclass(kw_only=True)\nclass Card(M, Contactor):\n'
        "    shelf: str | None = None",
        "    p = Load",
        "p",
        "M is no subclass of Device, so Card has no part p",
        "write p in the body of Card",
    ),
    "a part in a mixin that hides one of a base class": (
        'class M:\n    coil = Load("1", "2")\n'
        + CARD.replace("Card", "Base").replace("{body}", "")
        # Python reads coil from M, and the build would read it from Base.
        + "\nclass Card(M, Base): pass",
        '    coil = Load("1"',
        "coil",
        "M is no subclass of Device, so Card has no part coil",
        "write coil in the body of Card",
    ),
    "sides that define() sets": (
        CARD.replace("{body}", "def define(self): self.sides = 5; return super().define()"),
        "def define",
        "define",
        "5 is not a method that returns a Faces",
        'write a method that returns a Faces, such as def sides(self): return Faces(west="1 2 3")',
    ),
}
BLANK = ("the name of a pin is blank", "write the name that the device prints at the pin")
LEFT_OUT |= {
    f"a blank name in {call}": (
        CARD.replace("{body}", f"aux = {call}"),
        "aux = ",
        caret,
        *BLANK,
    )
    for call, caret in {
        'Earth("")': 'Earth("")',
        'Pin("  ")': 'Pin("  ")',
        'Load("")': 'Load("")',
        'Load("1", Return(""))': 'Return("")',
        'Contact(no=("1", ""))': 'Contact(no=("1", ""))',
    }.items()
}
KEPT = {
    "a symbol of a family that is no text": (
        "from ferrule.device import Each\n" + CARD.replace("{body}", "n = Each(symbol=5)"),
        "n = Each",
        "symbol=5",
        "symbol=5 is not text, and a symbol is named in quotes",
        'write the name of the symbol, such as symbol="coil"',
    ),
    "a symbol that is no text": (
        CARD.replace("{body}", 'aux = Load("1", symbol=5)'),
        "aux = Load",
        "symbol=5",
        "symbol=5 is not text, and a symbol is named in quotes",
        'write the name of the symbol, such as symbol="coil"',
    ),
    "an address that is no text": (
        CARD.replace("{body}", 'x = Input("1", address=5)'),
        "x = Input",
        "address=5",
        "address=5 is not a PLC address",
        'write it in quotes, as the PLC writes it, such as address="X001"',
    ),
    "a protection that no part has": (
        CARD.replace("{body}", 'a = Through("1", "2", protects="x")'),
        "a = Through",
        'protects="x"',
        "protects='x' is neither a fuse nor a breaker",
        'write protects="fuse" or protects="breaker"',
    ),
}


@pytest.mark.parametrize(
    ("case", "devices"),
    [(case, ["H1"]) for case in LEFT_OUT.values()]
    + [(case, ["H1", "X1", "X2"]) for case in KEPT.values()],
    ids=[*LEFT_OUT, *KEPT],
)
def test_a_mistake_in_a_part_class_is_one_finding_and_the_rest_builds(
    tmp_path: Path, case: tuple[str, str, str, str, str], devices: list[str]
) -> None:
    classes, line, caret, message, hint = case
    text = HEAD.replace("{classes}", classes)
    path, built = build_all(tmp_path, text)
    assert class_mistake(built) == f"{message}. Hint: {hint}."
    (finding,) = [f for f in built.findings if f.code == "part-class"]
    assert finding.where is not None
    assert (Path(finding.where.file), finding.where.line) == (path, line_of(text, line))
    assert caret_text(finding) == caret
    assert [device.tag for device in built.devices] == devices
    assert "H1:X1" in [str(end) for wire in built.wires for end in (wire.start, wire.end)]
    if len(devices) == 1:
        # A device that is left out has no other finding, and neither has its row.
        assert messages(built) == [("part-class", message)]


def test_the_classes_below_a_class_with_a_mistake_add_no_finding(tmp_path: Path) -> None:
    # Only Sub has devices, and its own mistake can't be read before Base is right.
    classes = "class Base(Device):\n    drawn_as = 5\nclass Card(Base):\n    part = 5"
    text = HEAD.replace("{classes}", classes)
    _, built = build_all(tmp_path, text)
    assert messages(built) == [("part-class", "5 is not a way to draw a device")]


def test_a_mistake_in_a_class_that_no_device_uses_is_a_finding(tmp_path: Path) -> None:
    classes = "class Card(Breaker, poles=1): pass\nclass Unused(Breaker, poles=9): pass"
    text = HEAD.replace("{classes}", classes)
    path, built = build_all(tmp_path, text)
    (finding,) = [f for f in built.findings if f.code == "part-class"]
    assert finding.where is not None
    assert (Path(finding.where.file), finding.where.line) == (path, line_of(text, "class Unused"))
    assert [device.tag for device in built.devices] == ["H1", "X1", "X2"]


def shared_file(folder: Path, monkeypatch: pytest.MonkeyPatch, name: str, text: str) -> None:
    """Write the module *name* in *folder*, and add the folder to `sys.path`.

    The drawing is in another folder. A recording runs each file in the folder
    of the drawing again. Python runs a file from any other folder once in a
    process.
    """
    (folder / f"{name}.py").write_text(text, encoding="utf-8")
    monkeypatch.syspath_prepend(str(folder))
    # The import adds the module, and the end of the test removes it.
    monkeypatch.setitem(sys.modules, name, None)
    monkeypatch.delitem(sys.modules, name)


def test_a_wrong_class_of_an_imported_file_is_a_finding_in_each_recording(
    tmp_path: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Python runs an imported file once. In the second recording the class statement doesn't run,
    # and the first device of the class brings the finding.
    parts = "from ferrule.hardware.generic import Breaker\nclass Card(Breaker, poles=9): pass\n"
    shared_file(tmp_path_factory.mktemp("shared"), monkeypatch, "wrong_parts", parts)
    text = HEAD.replace("{classes}", "from wrong_parts import Card")
    for _ in range(2):
        _, built = build_all(tmp_path, text)
        assert messages(built) == [("part-class", "9 is not a value of poles")]
        assert caret_text(built.findings[0]) == "poles=9"


# Each line is a wrong value in the body of a part class, with the start of its message.
WRONG_VALUES = {
    'takes = ["volts"]': "['volts'] is not a dict",
    "takes = 5": "5 is not a dict",
    "takes = None": "None is not a dict",
    'takes = {"va": "coil"}': "'coil' doesn't say what va= describes",
    'moves = ["coil"]': "['coil'] is not a dict",
    "moves = None": "None is not a dict",
    'moves = {"coil": 5}': "{'coil': 5} is not a dict",
    'moves = {"coil": "aux"}': "{'coil': 'aux'} is not a dict",
    "terminals = 5": "5 is not a tuple of pin names",
    'terminals = "A1 A2"': "'A1 A2' is not a tuple of pin names",
    'terminals = ("A1", 5, "A2")': "(5,) is not a tuple of pin names",
    'terminals = {"A1"}': "{'A1'} is not a tuple of pin names",
    'terminals = (t for t in ("A1", "A2"))': "<generator ob...rd.<genexpr>> is not a tuple",
    'moves = {"coil": {"coil"}}': "{'coil': {'coil'}} is not a dict",
    "links = property(lambda self: ())": "<property object> is not a tuple",
    "drawn_as = object()": "<object object> is not a way to draw a device",
    "links = 5": "5 is not a tuple",
    'links = "A1 A2"': "'A1 A2' is not a tuple",
    'links = ("A1", "A2")': "('A1',) is not a tuple",
    "contact_list = 5": "5 is not a ContactList",
    'contact_list = "aux"': "'aux' is not a ContactList",
    'contact_list = ContactList("aux", family="aux")': "the type has no option aux",
    "word_lists = 5": "5 is not a dict",
    'word_lists = ["aux"]': "['aux'] is not a dict",
    'word_lists = {"aux": 5}': "{'aux': 5} is not a dict",
    'word_lists = {"aux": "A B"}': "the type has no option aux",
    "labels = 5": "5 is not a dict",
    'labels = {"A1": 5, "A2": "2"}': "{'A1': 5} is not a dict",
    'channels = "s11"': "'s11' is not a tuple with a dict",
    'define = {"aux": 5}': "{'aux': 5} is not a method",
    "sides = 5": "5 is not a method",
    "define = property(lambda self: {})": "{} is not a method",
    "sides = property(lambda self: 5)": "5 is not a method",
    "sides = cached_property(lambda self: 5)": "5 is not a method",
    "check = 5": "5 is not a static method",
    "def check(self, view): return []": "check is not a static method",
    'contactor = "no"': "'no' is not True or False",
    "soft_starter = 1": "1 is not True or False",
    "drive = 1": "1 is not True or False",
    "resistive = 1": "1 is not True or False",
    "mech_interlock = 1": "1 is not True or False",
    'groundable = "no"': "'no' is not True or False",
    "estop = None": "None is not True or False",
    "def define(self): super().define()": "define() returns None, which is not a dict",
    'def define(self): return ["aux"]': "define() returns ['aux'], which is not a dict",
    "def sides(self): return 5": "sides() returns int",
    'aux = Contact(no="13")': '"13" can\'t be read as poles of two pins',
}
# The same for a call that gets something else than a pin name.
NO_PINS = [
    "aux = Pin(5)",
    "aux = Earth(5)",
    "aux = Load(5)",
    "aux = Load(Return(5))",
    'aux = Load("1", 5)',
    "aux = Contact(no=5)",
    'aux = Contact(nc=("1", 5))',
    'def define(self): return {**super().define(), "aux": Pin(5)}',
]


@pytest.mark.parametrize("body", [*WRONG_VALUES, *NO_PINS])
def test_a_value_of_a_wrong_type_is_one_finding(tmp_path: Path, body: str) -> None:
    imports = "from functools import cached_property\nfrom ferrule.contacts import ContactList\n"
    classes = imports + CARD.replace("{body}", body)
    text = HEAD.replace("{classes}", classes)
    path, built = build_all(tmp_path, text)
    ((code, message),) = messages(built)
    if body in NO_PINS:
        assert code == "part-type"
        assert message.endswith("declares a part of a device type, and accepts only pin names")
    else:
        assert code == "part-class"
        assert message.startswith(WRONG_VALUES[body])
    (finding,) = built.findings
    assert (Path(finding.where.file), finding.where.line) == (path, line_of(text, f"    {body}"))
    assert [device.tag for device in built.devices] == ["H1"]


@pytest.mark.parametrize("guards", ["5", '("A1",)'])
def test_a_guard_that_is_no_text_is_one_finding_and_the_device_stays(
    tmp_path: Path, guards: str
) -> None:
    body = f'aux = Contact(no=("1", "2"), guards={guards})'
    text = HEAD.replace("{classes}", CARD.replace("{body}", body))
    _, built = build_all(tmp_path, text)
    assert "is not the name of a pin or a part" in class_mistake(built)
    assert caret_text(refused(built)) == f"guards={guards}"
    assert [device.tag for device in built.devices] == ["H1", "X1", "X2"]


SERIES = """\
class Series(Device):
    coil = Load("A1", Return("A2"), symbol="coil")
    {listed}
    contact = Each(indexed=False)
    def define(self): return super().define() | {made}
@dataclass(kw_only=True)
class Card(Series):
    {option}"""
CONTACTS = 'contact_list = ContactList("contacts", family="contact")'
WORDS = 'word_lists = {"positions": "HAND OFF"}'
# Each case: a part class that is right.
RIGHT = {
    "a base class with a list of contacts": SERIES.format(
        listed=CONTACTS, made="self.contact_parts()", option='contacts: ContactsText = "NO"'
    ),
    "a base class with a list of words": SERIES.format(
        listed=WORDS, made="{}", option='positions: WordsText = "HAND OFF"'
    ),
    "no rule": "class Card(Contactor):\n    check = None",
    "a define() of the class": CARD.replace(
        "{body}", '@classmethod\n    def define(cls): return {"coil": cls.coil}'
    ),
    "a sides() of the class": CARD.replace(
        "{body}", "@classmethod\n    def sides(cls): return Faces()"
    ),
    "a define() with an argument filled in": CARD.replace(
        "{body}",
        'def _made(self, name): return {name: type(self).coil}\n    define = partialmethod(_made, "coil")',
    ),
    "takes with an annotation and no @dataclass": CARD.replace(
        "{body}", 'takes: dict = {"va": ("draw", "coil")}'
    ),
    "facts with ClassVar": "@dataclass(kw_only=True)\n"
    + CARD.replace(
        "{body}",
        'takes: ClassVar[dict] = {"va": ("draw", "coil")}\n'
        '    labels: ClassVar[dict] = {"A1": "1"}\n    part: ClassVar[str] = "X-1"',
    ),
    "a mixin whose part define() returns": 'class M:\n    lamp = Load("X1", Return("X2"))\n'
    "class Card(M, Contactor):\n"
    '    def define(self): return {**super().define(), "lamp": type(self).lamp}',
    "a mixin whose part define() builds on": 'class M:\n    spec = Load("X1", Return("X2"))\n'
    "class Card(M, Contactor):\n"
    '    def define(self): return {**super().define(), "x": Load(*type(self).spec.pins)}',
    "a mixin whose part the body uses": 'class M:\n    spec = Load("X1", Return("X2"))\n'
    "class Card(M, Device):\n    lamp = M.spec",
    "a mixin whose part the body replaces": 'class M:\n    coil = Load("X1", Return("X2"))\n'
    "class Card(M, Contactor):\n"
    '    coil = Load("A1", Return("A2"), symbol="coil")',
    "a part that uses a pin of a mixin": 'class M:\n    DC = Pin("24V")\n    CM = Pin("0V")\n'
    "class Card(M, Device):\n    a = Load(M.DC)\n    b = Load(M.CM)",
    "a part that uses a pin of another class": 'class Names:\n    DC = Pin("24V")\n'
    "class Card(Names, Contactor):\n    b = Load(Names.DC)",
    "a mixin with a pin and a terminals property": 'class M:\n    EX = Pin("9")\n    @property\n'
    '    def terminals(self): return ("1", self.EX)\n'
    'class Card(M, Device):\n    a = Load("1")',
    "a mixin with a pin that a property of the class reads": 'class M:\n    EX = Pin("9")\n'
    'class Card(M, Device):\n    a = Load("1")\n    @property\n'
    '    def terminals(self): return ("1", self.EX)',
    "a mixin with a part and a property": 'class M:\n    spec = Load("X1")\n    @property\n'
    '    def terminals(self): return ("1", type(self).spec.pins[0])\n'
    'class Card(M, Device):\n    a = Load("1")\n    b = Load("X1")',
    "a part made from the pins of a part of a mixin": 'class M:\n    spec = Load("X1", "X2")\n'
    "class Card(M, Device):\n    a = Load(*M.spec.pins)",
    "a part of a mixin that __post_init__ reads": 'class M:\n    spec = Load("X1")\n'
    "@dataclass(kw_only=True)\nclass Card(M, Contactor):\n"
    "    def __post_init__(self):\n        super().__post_init__()\n"
    "        self._extra = type(self).spec",
    "a sides property that reads what define() sets": CARD.replace(
        "{body}",
        'drawn_as = "block"\n    def define(self): self._west = "A1"; return super().define()\n'
        "    @property\n    def sides(self):\n        west = self._west\n"
        '        return lambda: Faces(west=west, east="A2")',
    ),
}
# A property that raises an AttributeError. Each name is one that a device reads.
RAISING = ["define", "sides", "terminals"]
TURNED = [
    '@property\n    def terminals(self): return ("A2", "A1")',
    'def define(self): self.terminals = ("A2", "A1"); return super().define()',
]
IMPORTS = """\
from functools import partialmethod
from typing import ClassVar
from ferrule.contacts import ContactList, ContactsText
from ferrule.device import Each
from ferrule.positions import WordsText
"""


@pytest.mark.parametrize("classes", RIGHT.values(), ids=list(RIGHT))
def test_a_right_part_class_is_no_finding(tmp_path: Path, classes: str) -> None:
    _, built = build_all(tmp_path, HEAD.replace("{classes}", IMPORTS + classes))
    assert "part-class" not in [f.code for f in built.findings]
    assert [device.tag for device in built.devices] == ["H1", "X1", "X2"]


def test_a_wrong_value_that_the_declaration_gives_to_a_fact_stands_at_the_fact(
    tmp_path: Path,
) -> None:
    body = "terminals: tuple = ()"
    classes = "@dataclass(kw_only=True)\n" + CARD.replace("{body}", body)
    text = HEAD.replace("{classes}", classes)
    text += '\nwith Location("Other"): X9 = Card("X9", terminals=5)\n'
    _, built = build_all(tmp_path, text)
    (finding,) = [f for f in built.findings if f.code == "part-class"]
    assert finding.message.startswith("5 is not a tuple of pin names")
    assert caret_text(finding) == "terminals"


@pytest.mark.parametrize("name", RAISING)
@pytest.mark.parametrize("kind", ["property", "cached_property"])
def test_an_attribute_error_in_a_property_stops_the_run_with_its_own_text(
    tmp_path: Path, name: str, kind: str
) -> None:
    body = f"@{kind}\n    def {name}(self): return self.nothing_here"
    classes = "from functools import cached_property\n" + CARD.replace("{body}", body)
    text = HEAD.replace("{classes}", classes)
    with pytest.raises(AttributeError, match="nothing_here") as raised:
        build_all(tmp_path, text)
    lines = [at.lineno + 1 for at in raised.traceback if Path(at.path).name == "panel.py"]
    assert lines[-1] == line_of(text, f"    def {name}")


def test_an_attribute_error_in_a_property_of_a_strip_has_its_own_text(tmp_path: Path) -> None:
    text = (
        "from ferrule import *\nclass Box(Strip):\n    A = Bank(2)\n    @property\n"
        "    def size(self): return None.nothing_here\n"
        'with Location("Main"): B1 = Box("B1")\nB1.size\n'
    )
    with pytest.raises(AttributeError, match="nothing_here"):
        build_all(tmp_path, text)


@pytest.mark.parametrize("body", TURNED)
def test_a_device_can_state_its_own_terminals(tmp_path: Path, body: str) -> None:
    text = HEAD.replace("{classes}", CARD.replace("{body}", body))
    project, built = build_all(tmp_path, text)
    assert "part-class" not in [f.code for f in built.findings]
    assert list(ferrule.record(project).device("X1").pins) == ["A2", "A1"]
    _, built = build_all(tmp_path, text.replace('("A2", "A1")', '("A2",)'))
    assert messages(built) == [("part-class", "terminals does not list A1")]


@pytest.mark.parametrize(
    ("listed", "option"),
    [(CONTACTS, "contacts: ContactsText"), (WORDS, "positions: WordsText")],
)
def test_a_list_without_its_option_names_the_option_to_declare(
    tmp_path: Path, listed: str, option: str
) -> None:
    classes = IMPORTS + SERIES.format(listed=listed, made="{}", option="pass")
    text = HEAD.replace("{classes}", classes)
    _, built = build_all(tmp_path, text)
    assert messages(built) == [("part-class", f"the type has no option {option.partition(':')[0]}")]
    assert built.findings[0].hint == f"declare it in Series: {option} | None = None"
    # The hint is right.
    _, built = build_all(tmp_path, text.replace("    pass", f"    {option} | None = None"))
    assert "part-class" not in [f.code for f in built.findings]


AUX = "which is 2 pins, 11 and 12. A jumper end is one pin"
LACKS = "which Card doesn't have"
# Each case: a line in the body of a contactor, and the findings of four devices with other `aux=`.
OPTIONS = {
    'tie = Jumper("aux", "A1")': [
        ("part-class", f"the Jumper tie of Card names aux, {AUX}"),
        ("unknown-pin", f"the Jumper tie of Card names aux, {LACKS}"),
    ],
    'tie = Joins("aux", "zz")': [
        ("unknown-pin", f"the Joins tie of Card names aux and zz, {LACKS}")
    ],
    'top = Attach("A1", "zz", kind="k")': [
        ("unknown-pin", f"the top face of Card names zz, {LACKS}")
    ],
    'x = Contact(no=("1", "2"), guards="zz")': [
        ("unknown-pin", f"the Contact x of Card guards zz, {LACKS}")
    ],
    'terminals = ("1L1", "2T1")': [
        ("part-class", "terminals does not list A1, A2, 3L2, 4T2, 5L3, 6T3, 11, 12")
    ],
    'drawn_as = "block"; west = "A1 A2"': [
        ("part-class", "1L1, 2T1, 3L2, 4T2, 5L3, 6T3 is in no list")
    ],
    'takes = {"va": ("draw", "coill")}': [
        ("part-class", "'va' names 'coill', which is not a part of Card")
    ],
}


@pytest.mark.parametrize("body", OPTIONS)
def test_devices_with_other_options_share_one_finding_in_any_order(
    tmp_path: Path, body: str
) -> None:
    devices = [
        f'    X{n} = Card("X{n}"{aux})'
        for n, aux in enumerate(["", ', aux="NO"', ', aux="NO NO"', ', aux="NC"'], start=1)
    ]
    said = []
    for order in (devices, devices[::-1], devices[2:] + devices[:2]):
        text = HEAD.replace("{classes}", f"class Card(Contactor):\n    {body}")
        text = text.replace('    X1 = Card("X1")\n    X2 = Card("X2")', "\n".join(order))
        _, built = build_all(tmp_path, text)
        found = [f for f in built.findings if f.code in ("part-class", "unknown-pin")]
        said.append(sorted((f.code, f.message, str(f.hint)) for f in found))
    assert said[0] == said[1] == said[2]
    assert [each[:2] for each in said[0]] == OPTIONS[body]


def test_two_wrong_ends_of_a_jumper_are_two_findings(tmp_path: Path) -> None:
    classes = 'class Card(Contactor):\n    tie = Jumper("coil", "poles")'
    _, built = build_all(tmp_path, HEAD.replace("{classes}", classes))
    assert len([f for f in built.findings if f.code == "part-class"]) == 2


@pytest.mark.parametrize("turned", [False, True])
def test_a_subclass_that_adds_a_pin_shares_the_finding_of_its_base(
    tmp_path: Path, turned: bool
) -> None:
    classes = CARD.replace("Card", "Base").replace("{body}", 'takes = {"va": ("draw", "coill")}')
    classes += '\nclass Card(Base):\n    x = Load("1", "2")'
    text = HEAD.replace("{classes}", classes)
    text = text.replace('X1 = Card("X1")' if turned else 'X2 = Card("X2")', 'B1 = Base("B1")')
    _, built = build_all(tmp_path, text)
    assert messages(built) == [("part-class", "'va' names 'coill', which is not a part of Base")]
    assert built.findings[0].hint == "use a part of Base: coil"


def test_a_wrong_class_leaves_out_what_its_post_init_mounts(tmp_path: Path) -> None:
    classes = """\
class Card(Contactor):
    part = 5
    def __post_init__(self):
        super().__post_init__()
        self.mount(AuxBlock(aux="NO"))"""
    _, built = build_all(tmp_path, HEAD.replace("{classes}", classes))
    assert messages(built) == [("part-class", "5 is not text")]
    assert [device.tag for device in built.devices] == ["H1"]


# Each case: the bodies of one mistake in a file of parts, and whether the devices stay.
SHARED = {
    "tie = Joins()": True,
    'tie = Group("coil", common=5)': True,
    'tie = Group("coil", common=())': True,
    'aux = Load("1", symbol=5)': True,
    "import ferrule.device; n = ferrule.device.Each(symbol=5)": True,
    'aux = Load("")': False,
    'aux = Earth("")': False,
    'aux = Load("1", polarized=5)': True,
    'aux = Input("1", address=5)': True,
    'aux = Through("1", "2", protects="x")': True,
    'aux = Contact(no=("1", "2"), guards=5)': True,
    'aux = Pin("1", wires=0)': True,
    'terminals = (Pin("A1", wires=0), "A2")': True,
    'aux = Load("1", Pin("2", wires=0))': True,
    'aux = Attach(kind="contact-block", stack=0)': True,
    'aux = Attach(kind="contact-block", plug=True, stack=1)': True,
    'aux = Load("1", draw=5)': True,
    'aux = Load("1", tolerance=tolerance_of(5))': True,
    'aux = Load("1", circuit="x")': True,
    'aux = Input("1", signal="x")': True,
    'tie = Joins("A1", "Z9")': True,
    "aux = Contact()": False,
    "aux = Load(5)": False,
    "aux = Contact(); moves = 5": False,
    'takes = {"va": ("draw", "coill")}': False,
    "part = 5": False,
}


@pytest.mark.parametrize("body", SHARED)
@pytest.mark.parametrize("used", ["Card", "Sub"])
def test_a_mistake_in_a_file_of_parts_is_a_finding_in_each_recording(
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    body: str,
    used: str,
) -> None:
    # Python runs an imported file once, so in the second recording no call of the file runs.
    parts = HEAD.partition("{classes}")[0] + CARD.replace("{body}", body)
    shared_file(tmp_path_factory.mktemp("shared"), monkeypatch, "wrong_calls", parts)
    # The statement of a subclass reports the mistake too, so the drawing has one only for `Sub`.
    below = "\nclass Sub(Card): pass" if used == "Sub" else ""
    text = HEAD.replace("{classes}", f"from wrong_calls import Card{below}")
    text = text.replace("= Card(", f"= {used}(")
    first, second = (build_all(tmp_path, text)[1] for _ in range(2))
    ours = [f for f in first.findings if Path(f.where.file).name == "wrong_calls.py"]
    assert len(ours) == 1
    assert list(map(str, second.findings)) == list(map(str, first.findings))
    assert ("X1" in [device.tag for device in second.devices]) == SHARED[body]


def test_a_wrong_connector_of_a_strip_is_a_finding_in_each_recording(
    tmp_path: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    parts = (
        "from ferrule import *\nfrom ferrule.parts import Connector\n"
        'M9 = Connector("M9", {1: "BN", 3: "BN"})\n'
        "class Box(Strip, connector=M9):\n    a = Terminals(2)\n"
    )
    shared_file(tmp_path_factory.mktemp("shared"), monkeypatch, "wrong_box", parts)
    text = (
        "from ferrule import *\nfrom wrong_box import Box\n"
        'with Location("Main"):\n    B1 = Box("B1").spare()\n'
    )
    said = [messages(build_all(tmp_path, text)[1]) for _ in range(2)]
    assert said[0] == said[1]
    assert ("part-class", "two pins have one color: 1 and 3 are BN") in said[1]


@pytest.mark.parametrize(
    "body",
    [
        'takes = {"va": ("draw", "coill")}',
        'power = Bus("rack", "coil")',
        'terminals = ("A1",)',
        'moves = {"coill": ("coil",)}',
        'ground = Earth("A2")',
        'tie = Joins("A1", "Z9")',
        'tie = Group("coill", common="A1")',
        'aux = Contact(no=("1", "2"), guards="coill")',
        'tie = Jumper("A1", "tpo:A2")',
        'def define(self): return {**super().define(), "tie": Joins("A1", "Z9")}',
    ],
)
def test_a_class_and_its_subclass_have_one_finding_whatever_the_order(
    tmp_path: Path, body: str
) -> None:
    classes = CARD.replace("Card", "Base").replace("{body}", body) + "\nclass Card(Base): pass"
    text = HEAD.replace("{classes}", classes).replace('X2 = Card("X2")', 'B1 = Base("B1")')
    turned = text.replace('X1 = Card("X1")', "X1").replace('B1 = Base("B1")', 'X1 = Card("X1")')
    turned = turned.replace("    X1\n", '    B1 = Base("B1")\n')
    said = []
    for each in (text, turned):
        _, built = build_all(tmp_path, each)
        said.append([(f.code, f.message, f.hint) for f in built.findings if "X1" not in str(f)])
    ours = [found for found in said[0] if found[0] != "device-unused"]
    assert len(ours) == 1
    assert "Card" not in "".join(ours[0])
    assert ours == [found for found in said[1] if found[0] != "device-unused"]


def test_a_subclass_with_other_pins_is_named_for_its_own_mistake(tmp_path: Path) -> None:
    classes = (
        CARD.replace("Card", "Base").replace("{body}", 'tie = Joins("A1", "A2")')
        + '\nclass Card(Base):\n    coil = Load("A1", "B2")'
    )
    _, built = build_all(tmp_path, HEAD.replace("{classes}", classes))
    message = "the Joins tie of Card names A2, which Card doesn't have"
    assert [m for code, m in messages(built) if code == "unknown-pin"] == [message]


@pytest.mark.parametrize(
    ("classes", "line", "message", "hint"),
    [
        (
            '@dataclass(kw_only=True)\nclass Card(Breaker, poles=1):\n    volts: dict = {"a": 1}',
            "    volts: dict",
            "the annotation makes volts a keyword of the declaration",
            "write it as a plain class attribute, such as volts = {'a': 1}, with no annotation",
        ),
        (
            "@dataclass(kw_only=True)\nclass Card(Breaker):\n    poles: list = [1, 2]",
            "    poles: list",
            "poles is an option that Card inherits, and only its class line changes it",
            "write class Card(Breaker, poles=(1, 2)), and remove poles: ... from the body",
        ),
        (
            "class Card(Breaker):\n    poles: int",
            "    poles: int",
            "poles is an option that Card inherits, and only its class line changes it",
            "write poles=1, 2 or 3 on the class line, such as class Card(Breaker, poles=1), and "
            "remove poles: ... from the body",
        ),
        (
            'class Card(Sensor, switching="PNP", contacts="NC"):\n    contacts = "NO"',
            "    contacts = ",
            "contacts is an option that Card inherits, and only its class line changes it",
            "write class Card(Sensor, switching='PNP', contacts='NO'), and remove "
            "contacts = 'NO' from the body",
        ),
    ],
    ids=["a dict", "a list", "a bare annotation", "a class line with keywords"],
)
def test_an_option_in_the_body_is_one_finding_at_its_line(
    tmp_path: Path, classes: str, line: str, message: str, hint: str
) -> None:
    text = HEAD.replace("{classes}", classes)
    path, built = build_all(tmp_path, text)
    (finding,) = built.findings
    assert (Path(finding.where.file), finding.where.line) == (path, line_of(text, line))
    assert (finding.code, finding.message, finding.hint) == ("part-class", message, hint)


def test_outside_a_recording_a_mistake_in_a_part_class_raises() -> None:
    with pytest.raises(PartError, match="the contact has no NO side and no NC side"):
        Contact()
    with pytest.raises(TypeError, match=r"^Bad\.part: 5 is not text\. Hint: write it in quotes"):

        class Bad(Device):
            coil = Load("A1", "A2")
            part = 5  # ty: ignore[invalid-assignment]


@pytest.mark.parametrize("made", ["ECX1040()", 'Mine("K1")', 'Mixed("K1")'])
def test_two_devices_with_equal_options_are_not_equal(tmp_path: Path, made: str) -> None:
    """Each type inherits `==` from a dataclass, and that of `Mixed` is no device type."""
    path = tmp_path / "line.py"
    path.write_text(
        "from dataclasses import dataclass\n"
        "from ferrule import *\n"
        "from ferrule.device import Device\n"
        "from ferrule.hardware.automationdirect import ECX1040\n"
        "@dataclass(kw_only=True)\n"
        "class Parent(Device): ...\n"
        "class Mine(Parent): ...\n"
        "@dataclass\n"
        "class Mixin:\n"
        "    note: str = ''\n"
        "class Mixed(Device, Mixin): ...\n"
        'with Location("Panel"):\n'
        f"    a, b = {made}, {made}\n"
        # A failed assert in the file stops the run.
        "assert a != b and a == a and len({a, b}) == 2\n",
        encoding="utf-8",
    )
    assert len(record(path).devices) == 2
