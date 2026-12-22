"""The contacts that a device lists in `aux=` or `contacts=`, and how a row names one.

A text such as "NO NO NC" and a dict such as {"25..26": "NO"} give the same
typed contacts. A row names a contact by its position, by its printed
numbers, or with no index when it is the only one of its kind. A row whose
words fit no single contact is a finding that lists the real ones.
"""

from __future__ import annotations

import json
from itertools import permutations
from pathlib import Path
from random import Random
from typing import Any

import pytest
from crossed import HYPOTHESIS, covering, cross
from refused import refused
from test_build import build_all, caret_text
from test_strips import wires

import ferrule
from ferrule.bom import bom
from ferrule.built import BuiltPartRef, BuiltPower, BuiltProject, BuiltRow
from ferrule.contacts import Contacts, read
from ferrule.findings import Finding
from ferrule.grid.page import package
from ferrule.project import RecordedProject
from ferrule.quantities import Wrong

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
L1, N = Rail.supply("L1", neutral="N", volts="120vac")
"""


def drawing(declarations: str, contact: str = "", classes: str = "") -> str:
    """Return a drawing with *declarations*, and a row that loads R9 through *contact*."""
    text = f"{HEAD}{classes}with MAIN:\n"
    text += '    R9 = ControlRelay("R9").spare("contact")\n'
    text += "".join(f"    {line}\n" for line in declarations.splitlines())
    row = f"with wire({contact}): load(R9)" if contact else "load(R9)"
    return f'{text}with Sheet("S"):\n    with power(L1, ret=N):\n        {row}\n'


def declared(kind: str, given: str = "", tag: str = "C1") -> str:
    """Return the declaration of one device of *kind*, with its coil and poles spare."""
    keys = {"Contactor": '.spare("coil", "poles")', "ControlRelay": '.spare("coil")'}
    option = "aux" if kind == "Contactor" else "contacts"
    return f'{tag} = {kind}("{tag}", {option}={given}){keys.get(kind, "")}'


def contacts(built: BuiltProject, tag: str = "C1") -> dict[str, tuple[str, ...]]:
    """Return the pins of each listed contact of device *tag*, by the name that rows use."""
    (device,) = [d for d in built.devices if d.tag == tag]
    return {p.name: p.pins for p in device.parts if p.name.split("[")[0] in ("aux", "contact")}


def through(built: BuiltProject, tag: str = "C1") -> tuple[str, str]:
    """Return the pins of device *tag* where the row comes in and goes out."""
    ends = [(start, end) for start, end, _ in wires(built)]
    (into,) = [end for start, end in ends if start == "L1"]
    (out,) = [start for start, end in ends if end == "R9:A1"]
    assert into.startswith(f"{tag}:") and out.startswith(f"{tag}:")
    return into.split(":")[1], out.split(":")[1]


def the_finding(built: BuiltProject) -> Finding:
    """Return the one finding that is not about a pin left unwired."""
    (found,) = [f for f in built.findings if f.code != "unconnected-pin"]
    return found


# ── the text and the dict ───────────────────────────────────────────────

NUMBERS = {
    "NO": [("13", "14")],
    "NC": [("11", "12")],
    "NO NO NC": [("13", "14"), ("23", "24"), ("31", "32")],
    "SPDT": [("11", "14", "12")],
    "DPDT": [("11", "14", "12"), ("21", "24", "22")],
    "3PDT": [("11", "14", "12"), ("21", "24", "22"), ("31", "34", "32")],
    "4PDT": [("11", "14", "12"), ("21", "24", "22"), ("31", "34", "32"), ("41", "44", "42")],
    "DPDT NO": [("11", "14", "12"), ("21", "24", "22"), ("33", "34")],
}


@pytest.mark.parametrize("kind", ["Contactor", "ControlRelay", "Pushbutton"])
@pytest.mark.parametrize("words", NUMBERS)
def test_a_text_numbers_the_contacts_by_position_and_function(
    tmp_path: Path, kind: str, words: str
) -> None:
    _, built = build_all(tmp_path, drawing(declared(kind, f'"{words}"')))
    assert list(contacts(built).values()) == NUMBERS[words]


SAME = {
    "NO NO NC": {"13..14": "NO", "23..24": "NO", "31..32": "NC"},
    "SPDT": {"11..14": "NO", "11..12": "NC"},
    "DPDT NO": {"11..14": "NO", "11..12": "NC", "21..24": "NO", "21..22": "NC", "33..34": "NO"},
}


@pytest.mark.parametrize("words", SAME)
def test_a_dict_with_the_same_numbers_gives_the_same_contacts(words: str) -> None:
    text = read("aux", words)
    assert isinstance(text, Contacts)
    assert read("aux", SAME[words]) == text
    # The NC side of a changeover contact can come first.
    assert read("aux", dict(reversed(SAME["SPDT"].items()))) == read("aux", "SPDT")
    assert (str(text), repr(text)) == (words, repr(words))


def test_a_lower_case_word_and_two_spdt_are_the_same_contacts() -> None:
    assert read("aux", "no No nc") == read("aux", "NO NO NC")
    assert read("aux", {"13..14": "no"}) == read("aux", "NO")
    assert read("aux", "SPDT SPDT") == read("aux", "DPDT")


def test_contacts_with_the_makers_numbers_write_themselves_as_a_dict() -> None:
    odd = read("aux", {"25..26": "NO", "31..32": "NC"})
    assert (str(odd), repr(odd)) == ("NO NC", "{'25..26': 'NO', '31..32': 'NC'}")


def test_a_class_line_gives_the_makers_numbers(tmp_path: Path) -> None:
    classes = 'class Odd(Contactor, aux={"25..26": "NO", "31..32": "NC"}):\n    part = "X-1"\n'
    text = drawing('C1 = Odd("C1").spare("coil", "poles")', 'C1.aux["25..26"]', classes)
    _, built = build_all(tmp_path, text)
    assert contacts(built) == {"aux[1]": ("25", "26"), "aux[2]": ("31", "32")}
    assert through(built) == ("25", "26")


def test_a_class_line_that_lists_no_contact_stops_the_class(tmp_path: Path) -> None:
    text = drawing("", classes='class Odd(Contactor, aux="NO CO"):\n    part = "X-1"\n')
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(TypeError, match="write SPDT for a changeover contact"):
        ferrule.record(path)


WORDS = (
    "write each contact as NO, NC, SPDT, DPDT, 3PDT or 4PDT, in physical order, "
    'such as aux="NO NO NC"'
)
BOTH = 'write both numbers with two dots between them, such as aux={"25..26": "NO"}'
ALONE = (
    "give each contact two numbers of its own. Only one NO and one NC can share a number, "
    "and they are then one changeover contact"
)
BAD_LISTS: dict[str, tuple[object, str, str]] = {
    "unknown word": ("NO XX", "aux='NO XX': XX is not a kind of contact", WORDS),
    "changeover": (
        "CO",
        "aux='CO': CO is not a kind of contact",
        "write SPDT for a changeover contact",
    ),
    "counted changeovers": (
        "2CO",
        "aux='2CO': 2CO is not a kind of contact",
        'write SPDT for a changeover contact: aux="DPDT"',
    ),
    "counted": ("2NO1NC", "aux='2NO1NC': 2NO1NC is not a kind of contact", 'write aux="NO NO NC"'),
    "counted with spaces": (
        "2 NO 1 NC",
        "aux='2 NO 1 NC': 2 is not a kind of contact",
        'write aux="NO NO NC"',
    ),
    "commas": ("NO, NC", "aux='NO, NC': NO, is not a kind of contact", 'write aux="NO NC"'),
    "blank": (" ", "aux=' ' lists no contact", WORDS),
    "no contact": ({}, "aux={} lists no contact", WORDS),
    "tuple": (("NO", "NC"), "aux=('NO', 'NC') is not a list of contacts", 'write aux="NO NC"'),
    "number": (2, "aux=2 is not a list of contacts", WORDS),
    "dash": (
        {"25-26": "NO"},
        "aux= has the key '25-26', which is not the two numbers of a contact",
        BOTH,
    ),
    "one number twice": (
        {"25..25": "NO"},
        "aux= has the key '25..25', which is not the two numbers of a contact",
        BOTH,
    ),
    "value": ({"25..26": "open"}, "aux= gives 25..26 the value 'open'", 'write "NO" or "NC"'),
    "throw in a dict": (
        {"11..14": "SPDT"},
        "aux= gives 11..14 the value 'SPDT'",
        "write each side of a changeover contact on its own, "
        'such as aux={"11..14": "NO", "11..12": "NC"}',
    ),
    "two NO share": (
        {"25..26": "NO", "25..28": "NO"},
        "aux= puts 25 in 25..26 and in 25..28",
        ALONE,
    ),
    "three share": (
        {"11..14": "NO", "11..12": "NC", "11..16": "NC"},
        "aux= puts 11 in 11..14 and 11..12 and in 11..16",
        ALONE,
    ),
    "same numbers": (
        {"11..12": "NO", "12..11": "NC"},
        "aux= puts 12 and 11 in 11..12 and in 12..11",
        ALONE,
    ),
}


@pytest.mark.parametrize("name", BAD_LISTS)
def test_a_list_that_cant_be_read_says_what_to_write(name: str) -> None:
    given, message, hint = BAD_LISTS[name]
    found = read("aux", given)
    assert isinstance(found, Wrong)
    assert (found.message, found.hint) == (message, hint)


@pytest.mark.parametrize(
    ("kind", "given", "message"),
    [
        ("Contactor", '"NO CO"', "aux='NO CO': CO is not a kind of contact"),
        ("ControlRelay", '"CO"', "contacts='CO': CO is not a kind of contact"),
        ("Pushbutton", '"CO"', "contacts='CO': CO is not a kind of contact"),
        ("Contactor", '{"A1..14": "NO"}', "A1 in aux= is a pin of coil on C1"),
        ("ControlRelay", "None", "contacts=None lists no contact"),
    ],
)
def test_a_declaration_with_a_bad_list_points_at_it(
    tmp_path: Path, kind: str, given: str, message: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(drawing(declared(kind, given)), encoding="utf-8")
    found = refused(ferrule.record(path))
    assert (found.code, found.frames[0].label) == ("option-value", message)
    assert caret_text(found) == f"{'aux' if kind == 'Contactor' else 'contacts'}={given}"


# ── a row names one contact ─────────────────────────────────────────────

THREE = declared("Contactor", '"NO NO NC"')
THROWS = declared("ControlRelay", '"DPDT NO"')
ONE_THROW = declared("ControlRelay", '"SPDT"')
FRONT = 'C1 = Contactor("C1", aux="NO").mount(AuxBlock(aux="NO NC")).spare("coil", "poles")'
FRONT_ALONE = 'C1 = Contactor("C1").mount(AuxBlock(aux="NO NC")).spare("coil", "poles")'
NAMED = [
    (THREE, "C1.aux[1]", ("13", "14")),
    (THREE, "C1.aux[2]", ("23", "24")),
    (THREE, 'C1.aux["23..24"]', ("23", "24")),
    (THREE, "~C1.aux[3]", ("31", "32")),
    (THREE, '~C1.aux["31..32"]', ("31", "32")),
    (THREE, "~C1.aux", ("31", "32")),
    (THROWS, "C1.contact[1]", ("11", "14")),
    (THROWS, "~C1.contact[1]", ("11", "12")),
    (THROWS, 'C1.contact["21..24"]', ("21", "24")),
    (THROWS, '~C1.contact["21..22"]', ("21", "22")),
    (THROWS, "C1.contact[3]", ("33", "34")),
    (ONE_THROW, "C1", ("11", "14")),
    (ONE_THROW, "~C1", ("11", "12")),
    (ONE_THROW, "~C1.contact[1]", ("11", "12")),
    (declared("Contactor", '"NO"'), "C1.aux", ("13", "14")),
    (declared("Contactor", '"NO"'), "C1.aux[1]", ("13", "14")),
    (declared("Pushbutton", '"NC NO"'), "C1", ("23", "24")),
    (declared("Pushbutton", '"NC NO"'), "~C1", ("11", "12")),
    (declared("Pushbutton", '"NC NO"'), 'C1.contact["23..24"]', ("23", "24")),
    (declared("EStop", '"NC NO"'), "~C1", ("11", "12")),
    (FRONT, "C1.aux[1]", ("13", "14")),
    (FRONT, "C1.aux[5]", ("53", "54")),
    (FRONT, 'C1.aux["53..54"]', ("53", "54")),
    (FRONT, "~C1.aux", ("61", "62")),
    (FRONT_ALONE, "C1.aux", ("53", "54")),
    (FRONT_ALONE, "~C1.aux[6]", ("61", "62")),
    (FRONT_ALONE.replace("NO NC", "NO"), "C1.aux[5]", ("53", "54")),
]


@pytest.mark.parametrize(("device", "contact", "pins"), NAMED)
def test_a_row_names_a_contact_by_position_by_numbers_or_as_the_only_one(
    tmp_path: Path, device: str, contact: str, pins: tuple[str, str]
) -> None:
    _, built = build_all(tmp_path, drawing(device, contact))
    assert through(built) == pins
    assert {f.code for f in built.findings} <= {"unconnected-pin"}


THREE_NAMES = (
    "name one by its position or its numbers: "
    "C1.aux[1] is 13..14, C1.aux[2] is 23..24 and ~C1.aux[3] is 31..32"
)
DOUBTS = [
    (
        THREE,
        "C1.aux",
        "bare-family",
        "C1.aux names 2 NO contacts",
        "name one by its position or its numbers: C1.aux[1] is 13..14 and C1.aux[2] is 23..24",
    ),
    (
        THREE,
        'C1.aux["13..24"]',
        "unknown-part",
        "13..24 is not one contact of C1. Its contacts are 13..14, 23..24 and 31..32",
        THREE_NAMES,
    ),
    (THREE, "C1.aux[4]", "unknown-part", "C1 has no part aux[4]", THREE_NAMES),
    (THREE, "C1.aux[1, 2]", "unknown-part", "C1.aux takes one index", THREE_NAMES),
    (
        THREE,
        'C1.aux["13"]',
        "unknown-part",
        "C1 has no part aux[13]",
        THREE_NAMES,
    ),
    (
        THREE,
        'C1.aux["24..23"]',
        "unknown-part",
        "24..23 is not one contact of C1. Its contact runs from 23 to 24",
        'write C1.aux["23..24"]',
    ),
    (
        declared("Contactor", '"NO NO"'),
        "~C1.aux",
        "no-nc",
        "C1.aux has no NC contact",
        "name one by its position or its numbers: C1.aux[1] is 13..14 and C1.aux[2] is 23..24",
    ),
    (
        THROWS,
        'C1.contact["11..12"]',
        "no-no",
        "11..12 is normally closed, and the row has no ~",
        'write ~C1.contact["11..12"], or C1.contact["11..14"] for its normally open side',
    ),
    (
        THROWS,
        '~C1.contact["11..14"]',
        "no-nc",
        "11..14 is normally open, and the row has a ~",
        'write C1.contact["11..14"], or ~C1.contact["11..12"] for its normally closed side',
    ),
    (
        declared("EStop", '"NC NC"'),
        "~C1",
        "bare-family",
        "C1 names 2 NC contacts",
        "name one by its position or its numbers: "
        "~C1.contact[1] is 11..12 and ~C1.contact[2] is 21..22",
    ),
    (
        FRONT,
        "C1.aux[2]",
        "unknown-part",
        "C1 has no part aux[2]",
        "name one by its position or its numbers: "
        "C1.aux[1] is 13..14, C1.aux[5] is 53..54 and ~C1.aux[6] is 61..62",
    ),
]


@pytest.mark.parametrize(("device", "contact", "code", "message", "hint"), DOUBTS)
def test_a_row_that_fits_no_single_contact_lists_the_real_ones(
    tmp_path: Path, device: str, contact: str, code: str, message: str, hint: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(drawing(device, contact), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    found = the_finding(built)
    assert (found.code, found.frames[0].label, found.hint) == (code, message, hint)
    # The row lands on no contact of C1.
    assert not [end for wire in wires(built) for end in wire[:2] if end.startswith("C1:")]


def test_a_contact_that_you_add_never_moves_the_row_of_a_front_block(tmp_path: Path) -> None:
    for own in ("NO", "NO NO", "NO NO NO NC"):
        text = drawing(FRONT.replace('aux="NO")', f'aux="{own}")'), "C1.aux[5]")
        _, built = build_all(tmp_path, text)
        assert through(built) == ("53", "54")


FIVE = '{"13..14": "NO", "23..24": "NO", "31..32": "NC", "41..42": "NC", "83..84": "NO"}'
FIFTH = f'C1 = Contactor("C1", aux={FIVE}).mount(AuxBlock(aux="NO NC"))'


def test_a_position_that_two_contacts_have_names_neither(tmp_path: Path) -> None:
    text = drawing(f'{FIFTH}.spare("coil", "poles")', "C1.aux[5]")
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    found = the_finding(built)
    assert (found.code, found.message) == (
        "bare-family",
        "C1.aux[5] names 2 contacts, 83..84 and 53..54",
    )
    assert found.hint == 'name one by its numbers: C1.aux["83..84"] or C1.aux["53..54"]'
    assert caret_text(found) == "C1.aux[5]"
    assert not [end for wire in wires(built) for end in wire[:2] if end.startswith("C1:")]
    # `.spare()` and `.pin()` read a position too.
    path.write_text(drawing(f'{FIFTH}.spare("aux[5]")'), encoding="utf-8")
    found = refused(ferrule.record(path))
    assert found.message == "C1.aux[5] names 2 contacts, 83..84 and 53..54"
    assert found.hint == 'name the pins of one: "83", "84" or "53", "54"'


@pytest.mark.parametrize("key", ["aux[1..6]", "aux[5..5]", "aux[4..5]"])
def test_a_range_over_a_position_that_two_contacts_have_names_both(
    tmp_path: Path, key: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(drawing(f'{FIFTH}.spare("{key}")'), encoding="utf-8")
    found = refused(ferrule.record(path))
    assert found.message == "C1.aux[5] names 2 contacts, 83..84 and 53..54"
    assert found.hint == 'name the pins of one: "83", "84" or "53", "54"'
    assert caret_text(found) == f'"{key}"'
    # The hint works, on a contactor with no block at that position too.
    for aux in (FIFTH, f'C1 = Contactor("C1", aux={FIVE})'):
        path.write_text(drawing(f'{aux}.spare("83", "84")'), encoding="utf-8")
        spares = [str(pin) for pin in ferrule.build(ferrule.record(path)).spares]
        assert [pin for pin in spares if pin.startswith("C1:")] == ["C1:83", "C1:84"]


def test_the_page_names_each_contact_as_a_row_names_it(tmp_path: Path) -> None:
    text = drawing(f'{FIFTH}.spare("coil", "poles")', 'C1.aux["83..84"], C1.aux["53..54"]')
    _, built = build_all(tmp_path, text)
    (device,) = [d for d in built.devices if d.tag == "C1"]
    names = [part.name for part in device.parts if part.name.startswith("aux")]
    assert names == [*(f"aux[{at}]" for at in range(1, 5)), "aux[83..84]", "aux[53..54]", "aux[6]"]
    assert set(names) <= set(device.moves["coil"])
    drawn = {
        glyph.part
        for page in package(built).pages
        for glyph in page.placed.grid.glyphs
        if glyph.device == "C1" and glyph.part is not None
    }
    assert drawn == {"aux[83..84]", "aux[53..54]"}


def test_a_position_that_two_contacts_have_is_no_mistake_until_a_row_names_it(
    tmp_path: Path,
) -> None:
    rest = (
        '.spare("coil", "poles", "aux[1]", "aux[2]", "aux[3]", "aux[4]", "aux[6]", "aux[83..84]")'
    )
    _, built = build_all(tmp_path, drawing(FIFTH + rest, 'C1.aux["53..54"]'))
    assert through(built) == ("53", "54")
    assert built.findings == []


def test_a_contactor_with_a_fifth_contact_clashes_with_its_front_block(tmp_path: Path) -> None:
    text = drawing(FRONT.replace('aux="NO")', 'aux="NO NO NO NO NO")'), 'C1.aux["53..54"]')
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    clash, row = [f for f in built.findings if f.code != "unconnected-pin"]
    assert clash.message == "C1 and C1's AuxBlock both print 53 and 54"
    assert clash.hint == (
        "choose a part for C1's AuxBlock whose labels differ from C1's, mount it on another host, "
        'or write the numbers that its maker prints in aux=, such as {"83..84": "NO"}'
    )
    assert row.message == "2 contacts of C1 print 53..54"
    assert row.hint == "give each contact numbers of its own"


# Each contact of a device: its position, its two numbers, and "NO" or "NC".
_Listed = list[tuple[int, tuple[str, str], str]]
DIGITS = {"NO": ("3", "4"), "NC": ("1", "2")}


def generated(words: str, first: int = 1) -> _Listed:
    """Return the contacts that the text *words* lists, numbered as EN 50005 marks them."""
    return [
        (at, (f"{at}{DIGITS[word][0]}", f"{at}{DIGITS[word][1]}"), word)
        for at, word in enumerate(words.split(), first)
    ]


def odd(words: str, tens: int, first: int = 1) -> _Listed:
    """Return the contacts of *words* with a maker's numbers, 101-102 and up for *tens* 10."""
    return [
        (at, (f"{tens + k}1", f"{tens + k}2"), word)
        for k, (at, word) in enumerate(enumerate(words.split(), first))
    ]


def as_dict(listed: _Listed) -> str:
    """Return the dict that a drawing writes for the contacts *listed*."""
    return repr({"..".join(ends): word for _, ends, word in listed})


def check_every_name(tmp_path: Path, declaration: str, family: str, contacts: _Listed) -> None:
    """Check a row for each position and each pair of numbers of the device C1.

    The row lands on the contact that it names. When two contacts have the
    position or the numbers, or none has them, the row gets one finding and
    lands on no contact.
    """
    last = max((at for at, _, _ in contacts), default=0)
    names = {f"[{at}]": [c for c in contacts if c[0] == at] for at in range(1, last + 2)}
    for _, ends, _ in contacts:
        names[f'["{"..".join(ends)}"]'] = [c for c in contacts if c[1] == ends]
    for index, meant in names.items():
        mark = "~" if meant and all(word == "NC" for *_, word in meant) else ""
        path = tmp_path / "panel.py"
        path.write_text(drawing(declaration, f"{mark}C1.{family}{index}"), encoding="utf-8")
        built = ferrule.build(ferrule.record(path))
        found = [
            f
            for f in built.findings
            if f.code not in ("unconnected-pin", "label-clash", "no-contacts")
        ]
        if len(meant) == 1:
            assert (index, through(built)) == (index, meant[0][1])
            assert found == []
        else:
            # A family with no contact has a finding of its own, about the name before the index.
            assert (index, len(found)) == (index, 1)
            code = "bare-family" if meant else "unknown-part"
            assert found[0].code == code
            assert not [end for wire in wires(built) for end in wire[:2] if end[:3] == "C1:"]


SIX = "NO NO NC NO NC NO".split()
OWN = {f"{n} contacts": " ".join(SIX[:n]) for n in range(7)}
FORMS = {"text": False, "dict": True}
FRONTS = {"no block": "", **{words: words for words in ("NO", "NC", "NO NC", "NC NO", "NO NC NO")}}


@pytest.mark.parametrize(
    ("own", "own_dict", "front", "front_dict"), cross(OWN, FORMS, FRONTS, FORMS)
)
def test_each_contact_of_a_contactor_and_its_front_block_answers_to_its_own_names(
    tmp_path: Path, own: str, own_dict: bool, front: str, front_dict: bool
) -> None:
    listed = odd(own, 10) if own_dict else generated(own)
    block = odd(front, 20, 5) if front_dict else generated(front, 5)
    aux = f", aux={as_dict(listed) if own_dict else repr(own)}" if own else ""
    device = f'C1 = Contactor("C1"{aux})'
    if front:
        device += f".mount(AuxBlock(aux={as_dict(block) if front_dict else repr(front)}))"
    check_every_name(tmp_path, f'{device}.spare("coil", "poles")', "aux", listed + block)


OWN_BUTTON = {name: OWN[name] for name in ("0 contacts", "1 contacts", "2 contacts", "3 contacts")}
STACKS = {
    "no block": [],
    "one": ["NO"],
    "two": ["NC", "NO"],
    "one of two": ["NO NC"],
    "mixed": ["NC", "NO NC", "NO"],
}


@pytest.mark.parametrize(
    ("own", "own_dict", "stack", "dict_at"),
    cross(OWN_BUTTON, FORMS, STACKS, {"no dict": None, "dict first": 0, "dict last": -1}),
)
def test_each_contact_of_a_button_and_its_blocks_answers_to_its_own_names(
    tmp_path: Path, own: str, own_dict: bool, stack: list[str], dict_at: int | None
) -> None:
    contacts = odd(own, 10) if own_dict else generated(own)
    written = f", contacts={as_dict(contacts) if own_dict else repr(own)}" if own else ""
    in_dict = None if dict_at is None or not stack else dict_at % len(stack)
    blocks: list[str] = []
    for k, words in enumerate(stack):
        first = len(contacts) + 1
        # The numbers of a dict are printed as the block has them, with no position in front.
        added = odd(words, 20, first) if k == in_dict else generated(words, first)
        blocks.append(f"ContactBlock(contacts={as_dict(added) if k == in_dict else repr(words)})")
        contacts += added
    device = f'C1 = Pushbutton("C1"{written})'
    if blocks:
        device += f".mount([{', '.join(blocks)}])"
    check_every_name(tmp_path, device, "contact", contacts)


def test_an_unwired_contact_is_named_by_either_name(tmp_path: Path) -> None:
    for name in ("aux[2]", "23..24"):
        text = drawing(THREE + f'.spare("aux[1]", "{name}")', "~C1.aux")
        _, built = build_all(tmp_path, text)
        assert built.findings == []


def test_the_sheet_keeps_the_name_that_the_row_wrote(tmp_path: Path) -> None:
    for device in (THREE, FRONT, FRONT_ALONE):
        _, built = build_all(tmp_path, drawing(device, '~C1.aux("7")'))
        (power,) = built.sheets[0].blocks
        assert isinstance(power, BuiltPower)
        (row,) = power.body
        assert isinstance(row, BuiltRow)
        (item,) = row.items
        assert isinstance(item, BuiltPartRef)
        assert (item.text, item.labels) == ("~C1.aux", ("7",))


# ── the types that list contacts ────────────────────────────────────────


def test_a_front_block_has_a_line_of_its_own_on_the_bom(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, drawing(FRONT_ALONE, "C1.aux"))
    assert [tags for _, kind, *_, tags in bom(built) if kind == "AuxBlock"] == ["C1"]


def test_a_contact_block_can_bring_several_contacts(tmp_path: Path) -> None:
    blocks = 'ContactBlock(contacts="NO NC"), ContactBlock(contacts="NO")'
    text = drawing(f'C1 = Pushbutton("C1").mount([{blocks}])', 'C1.contact["33..34"]')
    _, built = build_all(tmp_path, text)
    assert contacts(built) == {
        "contact[1]": ("13", "14"),
        "contact[2]": ("21", "22"),
        "contact[3]": ("33", "34"),
    }


def test_a_contact_block_with_the_makers_numbers_prints_them_as_written(tmp_path: Path) -> None:
    block = 'ContactBlock(contacts={"3..4": "NO"})'
    _, built = build_all(tmp_path, drawing(f'C1 = Pushbutton("C1").mount({block})', "C1"))
    assert contacts(built) == {"contact[1]": ("3", "4")}


@pytest.mark.parametrize(
    ("words", "pins", "missing", "stray"),
    [
        ("NC", '"11", "12"', "11 and 12", "13 or 14"),
        ("DPDT", '"11", "12", "14", "21", "22", "24"', "11, 12, 21, 22 and 24", "13"),
    ],
)
def test_the_generic_socket_warns_about_the_contacts_that_have_no_screw(
    tmp_path: Path, words: str, pins: str, missing: str, stray: str
) -> None:
    relay = f'C1 = ControlRelay("C1", contacts="{words}").mount(RelaySocket()).spare("coil")'
    _, built = build_all(tmp_path, drawing(relay, "~C1.contact[1]"))
    # The relay keeps its own numbers.
    assert through(built) == ("11", "12")
    found = the_finding(built)
    assert (found.code, found.level) == ("mount-misfit", "warning")
    assert found.message == (
        f"C1's RelaySocket has no screw for {missing} of C1, and C1 has no pin {stray} for the "
        "screws of C1's RelaySocket"
    )
    face = f'relay = Attach("A1", "A2", {pins}, kind="relay")'
    assert found.hint == (
        f"write a class for the socket whose relay face has each pin of C1, such as {face}. If "
        "its screws print other labels, list those in Attach(), and the pins of C1 in the same "
        "order in numbers="
    )
    # The hint is code that works.
    classes = f"from ferrule.parts import Attach\nclass Socket(RelaySocket):\n    {face}\n"
    text = drawing(relay.replace("RelaySocket", "Socket"), "~C1.contact[1]", classes)
    _, built = build_all(tmp_path, text)
    assert through(built) == ("11", "12")
    assert {f.code for f in built.findings} <= {"unconnected-pin"}


def socket(pins: tuple[str, ...], more: str = "") -> str:
    """Return a class Socket whose relay face lists *pins*, with *more* keywords on the face."""
    listed = ", ".join(f'"{pin}"' for pin in pins)
    return (
        "from ferrule.parts import Attach\nclass Socket(RelaySocket):\n"
        f'    relay = Attach({listed}, kind="relay"{more})\n'
        f'    module = Attach("{pins[0]}", "{pins[1]}", kind="coil")\n'
    )


SPDT_PINS = ("A1", "A2", "11", "12", "14")
ORDERS = list(permutations(SPDT_PINS))
# The sample has each pair of pins in each pair of places.
USUAL = set(covering(ORDERS))
SPDT_RELAY = 'C1 = ControlRelay("C1", contacts="SPDT").mount(Socket()).spare("coil")'


@pytest.mark.parametrize(
    "pins",
    [pytest.param(p, id="-".join(p), marks=() if p in USUAL else HYPOTHESIS) for p in ORDERS],
)
def test_a_relay_lands_on_the_screws_with_its_labels_in_any_order(
    tmp_path: Path, pins: tuple[str, ...]
) -> None:
    for contact, ends in (
        ("C1", ("11", "14")),
        ("~C1", ("11", "12")),
        ('C1.contact["11..14"]', ("11", "14")),
        ('~C1.contact["11..12"]', ("11", "12")),
    ):
        _, built = build_all(tmp_path, drawing(SPDT_RELAY, contact, socket(pins)))
        assert through(built) == ends
        assert {f.code for f in built.findings} <= {"unconnected-pin"}


@pytest.mark.parametrize("second", ["21 22 24", "24 21 22", "22 24 21"])
@pytest.mark.parametrize("first", ["11 12 14", "14 11 12", "12 14 11"])
def test_a_relay_with_two_changeovers_lands_on_its_labels(
    tmp_path: Path, first: str, second: str
) -> None:
    relay = 'C1 = ControlRelay("C1", contacts="DPDT").mount(Socket()).spare("coil")'
    classes = socket(tuple(f"A1 A2 {second} {first}".split()))
    for contact, ends in (
        ("C1.contact[1]", ("11", "14")),
        ("~C1.contact[1]", ("11", "12")),
        ("C1.contact[2]", ("21", "24")),
        ("~C1.contact[2]", ("21", "22")),
    ):
        _, built = build_all(tmp_path, drawing(relay, contact, classes))
        assert through(built) == ends


# Each relay: its class, and the label that each of its pins prints, the coil first.
RELAYS = {
    "plain": ("class K(ControlRelay):\n    pass\n", "A1 A2 13 14"),
    "SPDT": ('class K(ControlRelay, contacts="SPDT"):\n    pass\n', "A1 A2 11 12 14"),
    "DPDT": (
        'class K(ControlRelay, contacts="DPDT"):\n    pass\n',
        "A1 A2 11 12 14 21 22 24",
    ),
    "4PDT": (
        'class K(ControlRelay, contacts="4PDT"):\n    pass\n',
        "A1 A2 11 12 14 21 22 24 31 32 34 41 42 44",
    ),
    "numbers in a dict": (
        'class K(ControlRelay, contacts={"9..5": "NO", "9..1": "NC"}):\n    pass\n',
        "A1 A2 1 5 9",
    ),
    "coil renamed": (
        'class K(ControlRelay, contacts={"9..5": "NO", "9..1": "NC"}):\n'
        '    labels = {"A1": "13", "A2": "14"}\n',
        "13 14 1 5 9",
    ),
    "contact renamed": (
        "class K(ControlRelay):\n"
        '    contact = Contact(no=("11", "14"), nc=("11", "12"))\n'
        '    labels = {"11": "COM", "12": "BREAK", "14": "MAKE"}\n',
        "A1 A2 COM BREAK MAKE",
    ),
}
PLUGGED = 'C1 = K("C1").mount(Socket()).spare("coil")'


def orders(labels: tuple[str, ...]) -> list[tuple[str, ...]]:
    """Return each order of *labels*, or 200 of them when there are more than five."""
    if len(labels) <= 5:
        return list(permutations(labels))
    shuffled = Random(0)
    return [tuple(shuffled.sample(labels, len(labels))) for _ in range(200)]


def ordered(relays: list[str]) -> list[Any]:
    """Return a case for each of *relays* with each order of its labels.

    The usual run takes a sample that has each pair of labels in each pair
    of places that the orders have.
    """
    found = []
    for name in relays:
        every = orders(tuple(RELAYS[name][1].split()))
        usual = set(covering(every))
        found += [
            pytest.param(
                name, pins, id=f"{name}-{'-'.join(pins)}", marks=() if pins in usual else HYPOTHESIS
            )
            for pins in every
        ]
    return found


def landings(project: RecordedProject) -> dict[str, str]:
    """Return the label of the screw that each pin of the relay C1 is on, by the pin's label."""
    (relay,) = [rec for rec in project.devices if rec.type == "K"]
    found = {}
    for name, pin in relay.pins.items():
        socket_, screw = relay.screw(name)
        assert socket_.type == "Socket", f"{pin.text} is on no screw"
        found[pin.text] = socket_.pins[screw].text
    return found


def plugged(
    tmp_path: Path, relay: str, more: str, contact: str = ""
) -> tuple[RecordedProject, BuiltProject]:
    """Record and build the relay of `RELAYS` in the class Socket that *more* declares."""
    classes = f"from ferrule.parts import Contact\n{RELAYS[relay][0]}{more}"
    path = tmp_path / "panel.py"
    path.write_text(drawing(PLUGGED, contact, classes), encoding="utf-8")
    project = ferrule.record(path)
    return project, ferrule.build(project)


@pytest.mark.parametrize(("relay", "pins"), ordered(list(RELAYS)))
def test_each_pin_lands_on_the_screw_that_prints_its_label(
    tmp_path: Path, relay: str, pins: tuple[str, ...]
) -> None:
    project, built = plugged(tmp_path, relay, socket(pins))
    assert landings(project) == {pin: pin for pin in pins}
    assert "mount-misfit" not in {f.code for f in built.findings}


def test_a_relay_whose_coil_is_renamed_puts_its_contact_on_its_screws(tmp_path: Path) -> None:
    for contact, ends in (("C1", ("9", "5")), ("~C1", ("9", "1"))):
        _, built = plugged(tmp_path, "coil renamed", socket(("13", "14", "9", "5", "1")), contact)
        assert through(built) == ends


def pasted(found: Finding, text: str) -> str:
    """Return the class in *text* with the relay face that the hint of *found* gives."""
    line = found.hint[found.hint.index("relay = Attach(") :].split("). ")[0] + ")"
    (old,) = [each for each in text.splitlines() if each.startswith("    relay = ")]
    return text.replace(old, f"    {line}")


# The screws of sockets with other labels than the relay. An ice-cube socket prints NEMA
# numbers, and its 13 and 14 are labels of a plain relay's contact by chance.
OTHER_SCREWS = [
    ("SPDT", "13 14 9 1 5"),
    ("SPDT", "14 13 9 1 5"),
    ("SPDT", "13 14 9 5 1"),
    ("SPDT", "A1 A2 14 11 99"),
    ("DPDT", "13 14 9 1 5 12 4 8"),
    ("4PDT", "13 14 9 1 5 10 2 6 11 3 7 12 4 8"),
    *[
        ("SPDT", " ".join((*coil, *screws)))
        for coil in (("A1", "A2"), ("K1", "K2"))
        for screws in permutations(("COM", "NO", "NC"))
    ],
    *[
        (name, " ".join(f"S{n}" for n, _ in enumerate(labels.split())))
        for name, (_, labels) in RELAYS.items()
        if name != "plain"
    ],
]


@pytest.mark.parametrize(("relay", "screws"), OTHER_SCREWS)
def test_a_changeover_on_screws_with_other_labels_asks_for_the_numbers(
    tmp_path: Path, relay: str, screws: str
) -> None:
    text, labels = socket(tuple(screws.split())), RELAYS[relay][1].split()
    project, built = plugged(tmp_path, relay, text)
    # The pins pair in the order of the two faces.
    before = landings(project)
    assert before == dict(zip(labels, screws.split(), strict=True))
    found = the_finding(built)
    assert (found.code, found.level) == ("mount-misfit", "warning")
    each = [f"{pin} lands on {before[pin]}" for pin in labels]
    assert found.message == (f"on C1, {', '.join(each[:-1])} and {each[-1]}, by their order alone")
    assert found.hint.startswith(
        "write this line in Socket, or in a subclass of your own if ferrule ships Socket: "
    )
    assert found.hint.endswith(
        ". It states what lands where now. When the socket's datasheet says otherwise, change "
        "the order in numbers="
    )
    # The line builds, and it moves no pin.
    project, built = plugged(tmp_path, relay, pasted(found, text))
    assert landings(project) == before
    assert "mount-misfit" not in {f.code for f in built.findings}


def test_the_order_in_numbers_decides_which_screw_takes_a_pin(tmp_path: Path) -> None:
    text = socket(("K1", "K2", "COM", "NO", "NC"), ', numbers=("A1", "A2", "11", "14", "12")')
    for contact, ends in (("C1", ("COM", "NO")), ("~C1", ("COM", "NC"))):
        _, built = plugged(tmp_path, "SPDT", text, contact)
        assert through(built) == ends
        assert "mount-misfit" not in {f.code for f in built.findings}


@pytest.mark.parametrize("screws", ["13 14 9 5", "K1 K2 9 5", "A2 A1 9 5", "14 13 A1 9"])
def test_a_plain_contact_on_screws_with_other_labels_lands_in_order(
    tmp_path: Path, screws: str
) -> None:
    pins = screws.split()
    project, built = plugged(tmp_path, "plain", socket(tuple(pins)), "C1")
    assert landings(project) == dict(zip(["A1", "A2", "13", "14"], pins, strict=True))
    assert through(built) == (pins[2], pins[3])
    assert {f.code for f in built.findings} <= {"unconnected-pin"}


def test_the_line_for_a_socket_that_renames_its_screws_builds(tmp_path: Path) -> None:
    text = socket(("K1", "K2", "11", "12", "14")) + '    labels = {"11": "9", "14": "5"}\n'
    project, built = plugged(tmp_path, "SPDT", text)
    before = landings(project)
    assert before == {"A1": "K1", "A2": "K2", "11": "9", "12": "12", "14": "5"}
    project, built = plugged(tmp_path, "SPDT", pasted(the_finding(built), text))
    assert landings(project) == before
    assert not {f.code for f in built.findings} & {"mount-misfit", "labels-pin"}


def test_the_line_for_a_socket_that_ferrule_ships_builds_in_a_subclass(tmp_path: Path) -> None:
    head = "from ferrule.hardware.automationdirect import *\nfrom ferrule.parts import Attach\n"
    # The coil prints 13 and 14, and the plug names its pins as the type does.
    nema = "A1", "A2", "9", "1", "5", "12", "4", "8"
    listed = ", ".join(f'"{pin}"' for pin in nema)
    relay = (
        'class K(ADC_782_2C_24D, contacts={"9..5": "NO", "9..1": "NC", "12..8": "NO", '
        '"12..4": "NC"}):\n    labels = {"A1": "13", "A2": "14"}\n'
        f'    plug = Attach({listed}, kind="adc-782", plug=True)\n'
    )
    path = tmp_path / "panel.py"

    def built_with(classes: str, kind: str) -> tuple[dict[str, str], BuiltProject]:
        text = drawing(PLUGGED.replace("Socket", kind), classes=head + relay + classes)
        path.write_text(text, encoding="utf-8")
        project = ferrule.record(path)
        (rec,) = [rec for rec in project.devices if rec.type == "K"]
        found = {pin.text: rec.screw(name)[1] for name, pin in rec.pins.items()}
        return found, ferrule.build(project)

    before, built = built_with("", "ADC_782_2C_SKT")
    found = next(f for f in built.findings if f.code == "mount-misfit")
    assert "in a subclass of your own if ferrule ships ADC_782_2C_SKT" in found.hint
    mine = pasted(found, "class Mine(ADC_782_2C_SKT):\n    relay = ...\n")
    after, built = built_with(mine, "Mine")
    assert after == before
    assert "mount-misfit" not in {f.code for f in built.findings}


@pytest.mark.parametrize(
    ("relay", "pins", "numbers", "message"),
    [
        (
            "SPDT",
            "13 14 9 1 5",
            "13 14 9 1 5",
            "C1's Socket has no screw for A1, A2, 11 and 12 of C1, and C1 has no pin 13, 9, 1 or 5 "
            "for the screws of C1's Socket",
        ),
        (
            "DPDT",
            "K1 K2 COM NC NO",
            "A1 A2 11 12 14",
            "C1's Socket has no screw for 21, 22 and 24 of C1",
        ),
        (
            "plain",
            "K1 K2 1 2 3",
            "A1 A2 13 14 24",
            "C1 has no pin 24 for the screws of C1's Socket",
        ),
    ],
)
def test_numbers_that_do_not_match_the_pins_of_the_relay_are_a_finding(
    tmp_path: Path, relay: str, pins: str, numbers: str, message: str
) -> None:
    more = f", numbers={tuple(numbers.split())}"
    _, built = plugged(tmp_path, relay, socket(tuple(pins.split()), more))
    found = the_finding(built)
    assert (found.code, found.level) == ("mount-misfit", "warning")
    assert found.message == message
    listed = ", ".join(json.dumps(label) for label in RELAYS[relay][1].split())
    assert f'relay = Attach({listed}, kind="relay")' in found.hint


def test_a_plug_with_numbers_of_its_own_warns_about_a_pin_with_no_screw(tmp_path: Path) -> None:
    pins = '"A1", "A2", "11", "12", "14"'
    relay = (
        'from ferrule.parts import Attach\nclass K(ControlRelay, contacts="SPDT"):\n'
        f'    plug = Attach({pins}, kind="relay", plug=True, numbers=({pins}))\n'
    )
    _, built = build_all(tmp_path, drawing(PLUGGED.replace("Socket", "RelaySocket"), "C1", relay))
    assert through(built) == ("11", "14")
    assert "has no screw for 11 and 12 of C1" in the_finding(built).message


def test_a_wrong_entry_in_numbers_gets_the_label_to_write(tmp_path: Path) -> None:
    more = ', numbers=("A1", "A2", "11", "13", "12")'
    _, built = plugged(tmp_path, "SPDT", socket(("K1", "K2", "COM", "NO", "NC"), more))
    found = the_finding(built)
    assert found.message == (
        "C1's Socket has no screw for 14 of C1, and C1 has no pin 13 for the screws of C1's Socket"
    )
    assert found.hint == "in the numbers= of relay in Socket, write 14 in place of 13"


@pytest.mark.parametrize(("positions", "warns"), [("1 2 3", False), ("7 8 9", True)])
def test_two_connectors_of_a_kind_of_their_own_fit_when_they_share_a_position(
    tmp_path: Path, positions: str, warns: bool
) -> None:
    classes = (
        "from ferrule.device import Device\nfrom ferrule.parts import Attach, Load, Pin, Return\n"
        'class K(Device):\n    lamp = Load("BN", Return("BU"))\n'
        '    plug = Attach("BN", "BU", kind="ribbon", plug=True, numbers=("1", "4"))\n'
        'class Socket(Device):\n    a, b, c = Pin("X"), Pin("Y"), Pin("Z")\n'
        f'    port = Attach("X", "Y", "Z", kind="ribbon", numbers={tuple(positions.split())})\n'
    )
    path = tmp_path / "panel.py"
    path.write_text(drawing('C1 = K("C1").mount(Socket())', classes=classes), encoding="utf-8")
    found = {f.code for f in ferrule.build(ferrule.record(path)).findings}
    assert ("mount-misfit" in found) == warns


def test_the_numbers_of_a_connector_are_no_labels_of_the_plug(tmp_path: Path) -> None:
    classes = (
        "from ferrule.device import Device\nfrom ferrule.parts import Attach, Load, Pin, Return\n"
        'class K(Device):\n    lamp = Load("BN", Return("BU"))\n'
        '    plug = Attach("BN", "BU", kind="connector", plug=True)\n'
        'class Socket(Device):\n    a, b = Pin("X"), Pin("Y")\n'
        '    port = Attach("X", "Y", kind="connector", numbers=("1", "3"))\n'
    )
    path = tmp_path / "panel.py"
    path.write_text(drawing('C1 = K("C1").mount(Socket())', classes=classes), encoding="utf-8")
    project = ferrule.record(path)
    assert landings(project) == {"BN": "X", "BU": "Y"}
    assert "mount-misfit" not in {f.code for f in ferrule.build(project).findings}


def test_the_generic_socket_says_which_other_face_to_declare_again(tmp_path: Path) -> None:
    text = drawing(PLUGGED.replace("Socket", "RelaySocket"), "C1", RELAYS["coil renamed"][0])
    _, built = build_all(tmp_path, text)
    found = the_finding(built)
    assert 'relay = Attach("13", "14", "1", "5", "9", kind="relay")' in found.hint
    assert found.hint.endswith(". Declare module again too, with the pins of that class")


def test_a_relay_with_one_no_contact_fits_the_generic_socket(tmp_path: Path) -> None:
    relay = 'C1 = ControlRelay("C1").mount(RelaySocket(), Suppressor()).spare("coil")'
    _, built = build_all(tmp_path, drawing(relay, "C1"))
    assert through(built) == ("13", "14")
    assert built.findings == []


def test_a_class_that_states_its_own_contacts_takes_no_list(tmp_path: Path) -> None:
    classes = (
        "from ferrule.parts import Contact\n"
        "class Own(ControlRelay):\n"
        '    contact = Contact(no=("7", "8"))\n'
    )
    path = tmp_path / "panel.py"
    path.write_text(drawing('C1 = Own("C1", contacts="NO")', classes=classes), encoding="utf-8")
    found = refused(ferrule.record(path))
    assert found.frames[0].label == "Own states its own contacts, so it takes no contacts="
    assert found.hint == "leave contacts= out"


OWN_CONTACT = "    contact = Contact(no=('7', '8'))\n"
CLASS_STOPS = {
    "a contact under the name of the list": (
        "class K(Contactor):\n    aux = Contact(no=('25', '26'), nc=('25', '28'))\n",
        "K.aux: aux= lists the contacts of K. Write them on the class line, "
        'class K(Contactor, aux={"25..26": "NO", "25..28": "NC"}), and remove aux = ... from the '
        "body.",
    ),
    "a list and a contact of its own": (
        f"class K(ControlRelay, contacts='DPDT'):\n{OWN_CONTACT}",
        "K(contacts=...): K states its own contacts, so it takes no contacts=. Leave contacts= "
        "out, or remove the contact parts from the body.",
    ),
    "a list on a class whose base states a contact": (
        f"class J(ControlRelay):\n{OWN_CONTACT}class K(J, contacts='DPDT'):\n    pass\n",
        "K(contacts=...): K states its own contacts, so it takes no contacts=. Leave contacts= "
        "out, or remove the contact parts from the body.",
    ),
}


@pytest.mark.parametrize("name", CLASS_STOPS)
def test_a_class_that_states_its_contacts_twice_stops(tmp_path: Path, name: str) -> None:
    body, message = CLASS_STOPS[name]
    path = tmp_path / "panel.py"
    classes = f"from ferrule.parts import Contact\n{body}"
    path.write_text(drawing("", classes=classes), encoding="utf-8")
    with pytest.raises(TypeError) as caught:
        ferrule.record(path)
    assert str(caught.value) == message


@pytest.mark.parametrize("note", ["", ": object"])
@pytest.mark.parametrize(
    ("base", "option", "row"), [("Contactor", "aux", "C1.aux"), ("Pushbutton", "contacts", "C1")]
)
def test_a_contact_under_the_name_of_the_list_goes_on_the_class_line(
    tmp_path: Path, base: str, option: str, row: str, note: str
) -> None:
    path = tmp_path / "panel.py"
    head = "from ferrule.parts import Contact\n"
    body = f"class K({base}):\n    {option}{note} = Contact(no=('83', '84'))\n"
    path.write_text(drawing("", classes=head + body), encoding="utf-8")
    line = f'class K({base}, {option}={{"83..84": "NO"}})'
    with pytest.raises(TypeError) as caught:
        ferrule.record(path)
    assert line in str(caught.value)
    # The advice works.
    declaration = 'C1 = K("C1")' + ('.spare("coil", "poles")' if base == "Contactor" else "")
    _, built = build_all(tmp_path, drawing(declaration, row, f"{line}:\n    pass\n"))
    assert through(built) == ("83", "84")
    assert built.findings == []


def test_a_contact_in_the_body_takes_the_place_of_an_inherited_list(tmp_path: Path) -> None:
    classes = (
        "from ferrule.parts import Contact\n"
        "class J(ControlRelay, contacts='DPDT'):\n    pass\n"
        f"class K(J):\n{OWN_CONTACT}"
    )
    _, built = build_all(tmp_path, drawing('C1 = K("C1").spare("coil")', "C1", classes))
    assert contacts(built) == {"contact": ("7", "8")}
    assert through(built) == ("7", "8")


@pytest.mark.parametrize(("kind", "name"), [("Contactor", "aux"), ("Pushbutton", "contact")])
def test_a_contact_that_no_list_gives_says_to_add_one(tmp_path: Path, kind: str, name: str) -> None:
    path = tmp_path / "panel.py"
    path.write_text(drawing(f'C1 = {kind}("C1")', f"~C1.{name}"), encoding="utf-8")
    found = refused(ferrule.record(path))
    assert found.message == f"{kind} has no part '{name}'"
    option = "aux" if kind == "Contactor" else "contacts"
    assert found.hint == f'add {option}="NO" to the declaration of C1'


def test_two_blocks_that_print_their_own_numbers_say_to_write_the_words(tmp_path: Path) -> None:
    classes = 'class MB(ContactBlock, contacts={"3..4": "NO"}):\n    pass\n'
    path = tmp_path / "panel.py"
    for blocks in (
        "MB(), MB()",
        'MB("A"), MB("B")',
        'ContactBlock(contacts={"3..4": "NO"}), MB()',
        'MB(), ContactBlock(contacts={"3..4": "NO"})',
    ):
        text = drawing(f'C1 = Pushbutton("C1").mount([{blocks}])', 'C1.contact["3..4"]', classes)
        path.write_text(text, encoding="utf-8")
        built = ferrule.build(ferrule.record(path))
        clash, row = [f for f in built.findings if f.code != "unconnected-pin"]
        assert clash.code == "label-clash"
        block = "ContactBlock" if blocks.startswith("MB(), Contact") else "MB"
        assert clash.hint == (
            f'write contacts="NO" for the {block}, so that its place on the host gives the first '
            "digit of each number"
        )
        assert row.message == "2 contacts of C1 print 3..4"
    # A block whose numbers the host gives can print the numbers of a dict. The dict is wrong.
    blocks = 'ContactBlock(contacts={"23..24": "NO"}), ContactBlock(contacts="NO")'
    path.write_text(drawing(f'C1 = Pushbutton("C1").mount([{blocks}])', "C1.contact[2]"), "utf-8")
    clash = next(f for f in ferrule.build(ferrule.record(path)).findings if f.code == "label-clash")
    assert clash.hint.startswith('write contacts="NO" for the ContactBlock')
    # The hint works.
    text = drawing(
        'C1 = Pushbutton("C1").mount([MB(), MB()])',
        'C1.contact["23..24"]',
        classes.replace('{"3..4": "NO"}', '"NO"'),
    )
    _, built = build_all(tmp_path, text)
    assert through(built) == ("23", "24")
