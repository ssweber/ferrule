"""Selector switches: the type, its findings, its symbols and the pages that hold one."""

from __future__ import annotations

import contextlib
import io
import math
from pathlib import Path

import page_checks
import pytest
from refused import class_mistake
from test_build import build_all
from test_shapes import check_grid
from test_strips import wires
from ways import WAYS

import ferrule
from ferrule import fonts, symbols
from ferrule.built import BuiltProject
from ferrule.findings import Finding
from ferrule.flow import LEVEL
from ferrule.grid.layers import AtSlot
from ferrule.grid.page import Page, package
from ferrule.hardware.generic import Pushbutton, Selector
from ferrule.positions import Turn, Words, WordsText, read_words, row_name
from ferrule.scene import Circle, Line, Polygon
from ferrule.style import PRESETS

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
L1, N = Rail.supply("L1", neutral="N", volts="120vac")
with Location("Main"):
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    LS1 = LimitSwitch("LS1")
"""

HOA = 'hoa = Selector("SS1", "Pump", positions="HAND OFF AUTO", contacts="HAND AUTO")'
MODE = 'mode = Selector("SS2", "Heater", positions="OFF ON", contacts="ON")'


def drawing(declared: str, *rows: str) -> str:
    """Return a drawing that declares *declared* and has *rows* under one power(L1, ret=N)."""
    lines = "".join(f"        {row}\n" for row in rows)
    return f'{HEAD}    {declared}\nwith Sheet("S"):\n    with power(L1, ret=N):\n{lines}'


def built(text: str) -> BuiltProject:
    return ferrule.build(ferrule.record(Path("panel.py"), source=text))


def of_switch(text: str) -> list[Finding]:
    """Return the findings of *text*, without the ones about its spare relays and the limit switch."""
    others = ("ControlRelay(", "LimitSwitch(")
    return [
        f
        for f in built(text).findings
        if f.level != "info"
        and not any(other in line for other in others for line in f.frames[0].lines)
    ]


def finding_of(text: str) -> tuple[str, str, str]:
    """Return the code, the label and the hint of the one finding about the switch of *text*."""
    (found,) = of_switch(text)
    return found.code, found.frames[0].label, found.hint


# ── The type ───────────────────────────────────────────────────────────


def test_a_row_names_a_contact_by_the_position_that_closes_it(tmp_path: Path) -> None:
    text = drawing(
        HOA,
        "with wire(Or(hoa.hand, And(hoa.auto, LS1.no))): load(R1)",
        "with wire(hoa.off_auto): load(R2)",
        "load(R3)",
    )
    _, found = build_all(tmp_path, text)
    assert [str(f) for f in found.findings if f.level != "info"] == []
    # The numbers of a pushbutton's contacts: k3-k4 closes in HAND, and k1-k2 in the others.
    assert wires(found) >= {
        ("L1", "SS1:13", "L1"),
        ("L1", "SS1:23", "L1"),
        ("L1", "SS1:11", "L1"),
        ("SS1:24", "LS1:13", "1"),
    }


@pytest.mark.parametrize(
    ("positions", "contacts", "names"),
    [
        ('"HAND OFF AUTO"', '"HAND HAND_AUTO"', "hand off_auto hand_auto off"),
        ('"hand off auto"', '"Hand"', "hand off_auto"),
        ('"HAND OFF AUTO"', '["HAND AUTO", "HAND"]', "hand_auto off hand off_auto"),
        ('["LOW SPEED", "OFF", "HIGH SPEED"]', '["LOW SPEED"]', "low_speed off_high_speed"),
        ('["LOW SPEED", "OFF", "HIGH SPEED"]', '"OFF"', "off low_speed_high_speed"),
        ('"OFF ON"', '"ON"', "on off"),
        # Sides with one name have the place of their contact in the list.
        (
            '"HAND OFF AUTO"',
            '"HAND AUTO HAND"',
            "hand[1] off_auto[1] auto hand_off hand[3] off_auto[3]",
        ),
        ('"ON OFF"', '"ON OFF"', "on[1] off[1] off[2] on[2]"),
        ('"HAND OFF AUTO"', '"HAND OFF_AUTO"', "hand[1] off_auto[1] off_auto[2] hand[2]"),
        # A dict gives one side of each contact.
        ('"HAND OFF AUTO"', '{"5..6": "HAND", "7..8": "OFF_AUTO"}', "hand off_auto"),
        # Python can't read `.0_ii`, and `.spare` has another use.
        ('"I 0 II"', '"I"', "i pos_0_ii"),
        ('"SPARE ON"', '"ON"', "on pos_spare"),
        ('"0 POS_0"', '"POS_0"', "pos_0 pos_pos_0"),
    ],
)
def test_each_side_of_a_contact_has_the_words_of_its_positions_as_its_name(
    positions: str, contacts: str, names: str
) -> None:
    switch = f'hoa = Selector("SS1", positions={positions}, contacts={contacts})'
    (device,) = [d for d in built(drawing(switch, "load(R1)")).devices if d.tag == "SS1"]
    assert [part.name for part in device.parts] == names.split()


def test_a_dict_gives_the_numbers_that_the_maker_prints() -> None:
    switch = 'hoa = Selector("SS1", positions="HAND OFF AUTO", contacts={"5..6": "HAND"})'
    text = drawing(switch, "with wire(hoa.hand): load(R1)")
    assert of_switch(text) == []
    assert ("L1", "SS1:5", "L1") in wires(built(text))
    # The contact has no other side.
    code, label, _ = finding_of(drawing(switch, "with wire(hoa.hand.nc): load(R1)"))
    assert (code, label) == ("no-nc", "no normally closed side")


def test_a_part_class_fixes_the_words_on_its_class_line() -> None:
    maker = (
        'class Knob(Selector, positions=["LOW SPEED", "OFF"], contacts={"5..6": "LOW SPEED"}, '
        'spring="LOW_SPEED"):\n    part = "K1"\n'
    )
    text = drawing('knob = Knob("SS1")', "with wire(knob.low_speed): load(R1)")
    text = text.replace("L1, N =", maker + "L1, N =", 1)
    assert of_switch(text) == []
    assert ("L1", "SS1:5", "L1") in wires(built(text))
    wrong = ferrule.record(Path("panel.py"), source=text.replace('"5..6"', '"5"'))
    assert "has the key" in class_mistake(wrong)


def test_the_built_device_has_the_words_of_the_declaration() -> None:
    text = drawing(HOA, "with wire(hoa.hand): load(R1)")
    (device,) = [d for d in built(text).devices if d.tag == "SS1"]
    assert device.settings == {"positions": "HAND OFF AUTO", "contacts": "HAND AUTO"}


def test_the_drawn_position_never_changes_what_a_row_names() -> None:
    row = "with wire(mode.on): load(R1)"
    for spring in ("", ', spring="OFF"'):
        text = drawing(MODE.replace(")", f"{spring})"), row)
        assert ("L1", "SS2:13", "L1") in wires(built(text))


def test_print_lists_what_closes_each_side_of_a_contact() -> None:
    text = f"{HEAD}    {HOA}\nprint(hoa)\n"
    with contextlib.redirect_stdout(io.StringIO()) as out:
        ferrule.record(Path("panel.py"), source=text)
    assert [line.split("  ")[-1].strip() for line in out.getvalue().splitlines()[1:]] == [
        "hoa.hand",
        "hoa.off_auto",
        "hoa.auto",
        "hoa.hand_off",
    ]
    assert "11-12  closed in OFF or AUTO" in out.getvalue()


# ── Findings ───────────────────────────────────────────────────────────


HAND_AUTO = (
    "hoa.hand closes in HAND, hoa.off_auto closes in OFF or AUTO, "
    "hoa.auto closes in AUTO, hoa.hand_off closes in HAND or OFF"
)


@pytest.mark.parametrize(
    ("positions", "contacts", "item", "hint"),
    [
        # The name of a contact in another case, or with its words in another order.
        ("HAND OFF AUTO", "HAND AUTO", "HAND", "hoa.hand closes in HAND"),
        (
            "HAND OFF AUTO",
            "HAND HAND",
            "HAND",
            "hoa.hand[1] closes in HAND, hoa.hand[2] closes in HAND",
        ),
        ("OFF ON", "ON OFF", "OFF", "hoa.off[1] closes in OFF, hoa.off[2] closes in OFF"),
        ("HAND OFF AUTO", "HAND", "auto_off", "hoa.off_auto closes in OFF or AUTO"),
        ("AUTO HAND OFF", "HAND_OFF", "HAND_OFF", "hoa.hand_off closes in HAND or OFF"),
        # Any other word gets each contact of the switch.
        ("HAND OFF AUTO", "HAND AUTO", "off", HAND_AUTO),
        ("HAND OFF AUTO", "HAND AUTO", "manual", HAND_AUTO),
        ("OFF ON", "ON", "run", "hoa.on closes in ON, hoa.off closes in OFF"),
    ],
)
@pytest.mark.parametrize("side", ["", ".nc"])
def test_a_word_that_names_no_contact_gets_the_real_ones_with_what_closes_them(
    positions: str, contacts: str, item: str, hint: str, side: str
) -> None:
    switch = f'hoa = Selector("SS1", positions="{positions}", contacts="{contacts}")'
    text = drawing(switch, f"with wire(hoa.{item}{side}): load(R1)", "load(R2)")
    (found,) = [f for f in of_switch(text) if f.code == "unknown-part"]
    assert (found.frames[0].label, found.hint) == (f"Selector has no part {item!r}", hint)


def test_the_hint_gives_a_contact_with_the_numbers_of_its_maker_one_side() -> None:
    switch = 'hoa = Selector("SS1", positions="HAND OFF AUTO", contacts={"5..6": "HAND"})'
    text = drawing(switch, "with wire(hoa.auto): load(R1)", "load(R2)")
    (found,) = [f for f in of_switch(text) if f.code == "unknown-part"]
    assert found.hint == "hoa.hand closes in HAND"


def test_a_word_that_names_two_contacts_lists_both() -> None:
    switch = HOA.replace("HAND AUTO", "HAND HAND").replace("HAND OFF HAND", "HAND OFF AUTO")
    code, _, hint = finding_of(drawing(switch, "with wire(hoa.hand): load(R1)"))
    assert code == "bare-family"
    assert "hoa.hand[1] is 13..14 and hoa.hand[2] is 23..24" in hint
    assert of_switch(drawing(switch, "with wire(hoa.hand[2]): load(R1)")) == []


def test_the_switch_alone_names_no_contact_when_it_has_two() -> None:
    text = drawing(HOA, "with wire(hoa): load(R1)")
    (found,) = [f for f in of_switch(text) if f.code != "unconnected-pin"]
    assert (found.code, "hoa.hand" in found.hint) == ("no-default", True)
    assert of_switch(drawing(MODE, "with wire(mode): load(R1)")) == []


def row_of(item: str, positions: str, contacts: WordsText) -> str:
    """Return a drawing whose one row goes through *item* of the switch `hoa`."""
    switch = f'hoa = Selector("SS1", positions="{positions}", contacts={contacts!r})'
    return drawing(switch, f"with wire({item}): load(R1)")


def pins_of(text: str) -> str:
    """Return the pins of SS1 that the wires of *text* land on."""
    ends = {end for start, stop, _ in wires(built(text)) for end in (start, stop)}
    return " ".join(sorted(end.removeprefix("SS1:") for end in ends if end.startswith("SS1:")))


@pytest.mark.parametrize(
    ("positions", "contacts", "item", "pins"),
    [
        ("HAND OFF AUTO", "HAND AUTO", "hoa.hand", "13 14"),
        ("HAND OFF AUTO", "HAND AUTO", "hoa.off_auto", "11 12"),
        ("HAND OFF AUTO", "HAND AUTO", "hoa.auto", "23 24"),
        ("HAND OFF AUTO", "HAND AUTO", "hoa.hand_off", "21 22"),
        ("OFF ON", "ON", "hoa", "13 14"),
        ("OFF ON", "ON", "hoa.off", "11 12"),
        # The contact that the declaration lists comes first, and an index names the other one.
        ("ON OFF", "ON OFF", "hoa.on", "13 14"),
        ("ON OFF", "ON OFF", "hoa.off", "23 24"),
        ("ON OFF", "ON OFF", "hoa.off[1]", "11 12"),
        ("ON OFF", "ON OFF", 'hoa.off["11..12"]', "11 12"),
        ("ON OFF", "ON OFF", "hoa.on[2]", "21 22"),
        ("HAND OFF AUTO", "HAND HAND", "hoa.off_auto[2]", "21 22"),
        ("HAND OFF AUTO", {"13..14": "HAND", "21..22": "OFF_AUTO"}, "hoa.off_auto", "21 22"),
        ("I 0 II", "I II", "hoa.pos_0_ii", "11 12"),
    ],
)
def test_the_name_of_a_side_lists_the_positions_that_close_it(
    positions: str, contacts: WordsText, item: str, pins: str
) -> None:
    text = row_of(item, positions, contacts)
    assert (of_switch(text), pins_of(text)) == ([], pins)


HANDS = ("HAND OFF AUTO", "HAND AUTO")


@pytest.mark.parametrize(
    ("switch", "item", "hint", "pins"),
    [
        (HANDS, "hoa.hand.nc", "hoa.off_auto", "11 12"),
        (HANDS, "hoa.auto.nc", "hoa.hand_off", "21 22"),
        (HANDS, "hoa.off_auto.nc", "hoa.hand", "13 14"),
        (HANDS, "hoa.hand.no", "hoa.hand", "13 14"),
        (HANDS, "~hoa.hand", "hoa.off_auto", "11 12"),
        (HANDS, 'hoa.hand.nc("5")', 'hoa.off_auto("5")', "11 12"),
        (HANDS, 'hoa.hand("5").nc', 'hoa.off_auto("5")', "11 12"),
        (HANDS, '~hoa.hand("5")', 'hoa.off_auto("5")', "11 12"),
        (HANDS, 'hoa.hand.no("5")', 'hoa.hand("5")', "13 14"),
        (HANDS, "[hoa][0].hand.nc", "hoa.off_auto", "11 12"),
        (HANDS, 'hoa.hand["13..14"].nc', "hoa.off_auto", "11 12"),
        (("HAND OFF AUTO", "HAND HAND"), "hoa.hand[2].nc", "hoa.off_auto[2]", "21 22"),
        (("HAND OFF AUTO", "HAND HAND"), "hoa.hand[2].no", "hoa.hand[2]", "23 24"),
        (("ON OFF", "ON OFF"), "hoa.off.nc", "hoa.on[2]", "21 22"),
        (("OFF ON", "ON"), "hoa.nc", "hoa.off", "11 12"),
        (("OFF ON", "ON"), "hoa.no", "hoa", "13 14"),
        (("OFF ON", "ON"), '~hoa("5")', 'hoa.off("5")', "11 12"),
        (("I 0 II", "I II"), "hoa.i.nc", "hoa.pos_0_ii", "11 12"),
        # A contact with the numbers of its maker has one side, and another contact can be closed
        # in the other positions.
        (("ON OFF", {"3..4": "ON", "1..2": "OFF"}), "hoa.on.nc", "hoa.off", "1 2"),
    ],
)
def test_a_side_on_a_selector_contact_gets_the_name_to_write(
    switch: tuple[str, WordsText], item: str, hint: str, pins: str
) -> None:
    text = row_of(item, *switch)
    mark = "~" if "~" in item else ".no" if ".no" in item else ".nc"
    assert finding_of(text) == (
        "side-spelling",
        f"{mark} on a contact of a selector switch, whose name says where it is closed",
        f"write {hint}",
    )
    # The row goes on with that contact.
    assert pins_of(text) == pins
    written = row_of(hint, *switch)
    assert (of_switch(written), pins_of(written)) == ([], pins)


@pytest.mark.parametrize(
    ("contacts", "item", "hint"),
    [
        ("HAND HAND", "hoa.hand.nc", "write hoa.off_auto[1] or hoa.off_auto[2]"),
        ("HAND HAND", "hoa.hand.no", "write hoa.hand[1] or hoa.hand[2]"),
        ("HAND AUTO", "hoa.nc", HAND_AUTO),
        ("HAND AUTO", "hoa.no", HAND_AUTO),
        ("HAND AUTO", "~hoa", HAND_AUTO),
    ],
)
def test_a_side_on_several_selector_contacts_lists_the_names(
    contacts: str, item: str, hint: str
) -> None:
    switch = f'hoa = Selector("SS1", positions="HAND OFF AUTO", contacts="{contacts}")'
    code, _, said = finding_of(drawing(switch, f"with wire({item}): load(R1)"))
    assert (code, said) == ("side-spelling", hint)


def test_not_on_a_selector_contact_gets_the_name_to_write() -> None:
    code, _, hint = finding_of(drawing(HOA, "with wire(not hoa.hand): load(R1)"))
    assert (code, hint) == ("no-truth", "write hoa.off_auto")


def test_the_numbers_of_the_other_side_get_its_name() -> None:
    text = drawing(HOA, 'with wire(hoa.hand["11..12"]): load(R1)')
    assert finding_of(text) == (
        "unknown-part",
        "11..12 is closed in OFF or AUTO",
        "write hoa.off_auto",
    )


WRONG = [
    ('positions="HAND OFF AUTO", contacts="HAND MAN"', "contacts= has MAN, which is not a pos"),
    ('positions="HAND OFF AUTO", contacts="AUTO_HAND"', "are in another order in positions="),
    ('positions="HAND OFF AUTO", contacts="HAND_OFF_AUTO"', "closed in every position"),
    ('positions="HAND OFF AUTO", contacts="HAND, AUTO"', "has other marks between its words"),
    ('positions="HAND OFF AUTO", contacts=""', "lists no word"),
    ('positions="HAND OFF AUTO", contacts=None', "contacts=None is not a list of words"),
    ('positions="HAND OFF AUTO", contacts={}', "lists no contact"),
    ('positions="HAND OFF AUTO", contacts={"13": "HAND"}', "has the key '13'"),
    ('positions="HAND OFF AUTO", contacts={"13..14": 1}', "gives 13..14 the value 1"),
    (
        'positions="HAND OFF AUTO", contacts={"13..14": "HAND", "14..13": "AUTO"}',
        "lists the contact 14..13 twice",
    ),
    ('positions="HAND OFF HAND", contacts="HAND"', "positions= has HAND twice"),
    ('positions=["ON-1", "ON 1"], contacts="ON_1"', "ON-1 and ON 1, which have one name"),
    ('positions=["A", "B", "A B"], contacts="A"', "closes in A B from one that closes in A and B"),
    ('positions=["B", "A", "A B"], contacts="A_B"', "because both are a_b"),
    ('positions="HAND", contacts="HAND"', "positions= has 1 position, and"),
    ('positions="A B C D", contacts="A"', "positions= has 4 positions, and"),
    ('positions={"13..14": "HAND"}, contacts="HAND"', "is not a list of words"),
    ('positions="OFF -", contacts="OFF"', "has '-', which is no word"),
    ('positions="IN OUT", contacts="IN"', "Python can't read .in after a dot"),
    ('positions="1 0 2", contacts="1"', "Python can't read .1 after a dot"),
    ('positions="SPARE OFF", contacts="SPARE"', "Selector has another use for .spare"),
    ('positions="SPRING OFF", contacts="SPRING"', "Selector has another use for .spring"),
    ('positions="HAND OFF AUTO", contacts="HAND", spring="MAN"', "spring= has MAN, which is"),
    ('positions="OFF ON", contacts="ON", spring="OFF ON"', "spring= names every position"),
    ('positions="HAND OFF AUTO", contacts="HAND", spring="OFF"', "OFF, the middle position"),
    ('positions="HAND OFF AUTO", contacts="HAND", spring="HAND OFF"', "OFF, the middle position"),
    ('positions=("HAND", "OFF"), contacts="HAND"', "is not a list of words"),
    ('positions="HAND OFF", contacts=("HAND", "OFF")', "is not a list of words"),
    ('positions="HAND OFF AUTO"', "Selector needs contacts=, and the declaration leaves it out"),
    ('contacts="HAND AUTO"', "Selector needs positions=, and the declaration leaves it out"),
]


@pytest.mark.parametrize(("options", "label"), WRONG, ids=[options for options, _ in WRONG])
def test_a_switch_that_can_not_be_read_is_one_finding_at_the_declaration(
    options: str, label: str
) -> None:
    code, found, hint = finding_of(drawing(f'hoa = Selector("SS1", {options})', "load(R1)"))
    assert code == "option-value"
    assert label in found
    assert hint


@pytest.mark.parametrize(
    ("options", "again", "row"),
    [
        (
            'positions="1 OFF 2", contacts="1_2"',
            'positions="POS_1 OFF POS_2", contacts="POS_1_POS_2"',
            "pos_1_pos_2",
        ),
        (
            'positions="1 0 2", contacts="1 2", spring="2"',
            'positions="POS_1 0 POS_2", contacts="POS_1 POS_2", spring="POS_2"',
            "pos_2",
        ),
        (
            'positions=["1 SPEED", "OFF"], contacts={"5..6": "1 SPEED"}',
            'positions=["POS_1 SPEED", "OFF"], contacts={"5..6": "POS_1 SPEED"}',
            "pos_1_speed",
        ),
        (
            'positions="SPARE OFF ON", contacts="SPARE ON"',
            'positions="POS_SPARE OFF ON", contacts="POS_SPARE ON"',
            "pos_spare",
        ),
    ],
)
def test_the_hint_for_a_name_that_a_row_can_not_write_is_a_declaration_that_builds(
    options: str, again: str, row: str
) -> None:
    _, _, hint = finding_of(drawing(f'hoa = Selector("SS1", {options})', "load(R1)"))
    assert hint == f"give each such position another word, such as {again}"
    fixed = drawing(f'hoa = Selector("SS1", {again})', f"with wire(hoa.{row}): load(R1)")
    assert of_switch(fixed) == []


def test_a_tuple_on_a_class_line_holds_the_lists_that_a_declaration_picks_from() -> None:
    maker = 'class Knob(Selector, positions=("OFF ON", "HAND OFF AUTO")):\n    part = "K1"\n'
    for positions, count in (("OFF ON", 0), ("HAND OFF AUTO", 0), ("A B", 1)):
        word = positions.split()[-1]
        knob = f'knob = Knob("SS1", positions="{positions}", contacts="{word}")'
        text = drawing(knob, f"with wire(knob.{word.lower()}): load(R1)").replace(
            "L1, N =", f"{maker}L1, N =", 1
        )
        assert len(of_switch(text)) == count


def test_the_hint_names_the_other_parts_and_the_screws_of_a_switch() -> None:
    lit = (
        "from ferrule.parts import Load, Return\n"
        "    class Lit(Selector):\n"
        '        lamp = Load("X1", Return("X2"), symbol="lamp")\n'
        '    hoa = Lit("SS1", positions="HAND OFF AUTO", contacts="HAND AUTO")'
    )

    def hint(name: str) -> str:
        text = drawing(lit, f"with wire(hoa.{name}): load(R1)")
        (found,) = (f for f in built(text).findings if f.code == "unknown-part")
        return found.hint

    assert hint("light") == f"{HAND_AUTO}; it also has hoa.lamp"
    assert hint("X1").startswith("X1 is a screw of SS1, not a part")


def test_one_option_can_not_list_words_and_contacts() -> None:
    with pytest.raises(TypeError, match="both read contacts="):
        type("Both", (Selector,), {"contact_list": Pushbutton.contact_list})


def test_words_print_as_a_drawing_writes_them() -> None:
    for given in ("HAND OFF", ["LOW SPEED", "OFF"], ["1/2", "FULL"], {"13..14": "HAND"}):
        read = read_words("contacts", given, "HAND", numbered=True)
        assert isinstance(read, Words) and repr(read) == repr(given)
    assert row_name(" High-Speed 2 ") == "high_speed_2"


# ── The position that the page draws ───────────────────────────────────


@pytest.mark.parametrize(
    ("positions", "closes", "springs", "symbol"),
    [
        ("HAND OFF AUTO", (0,), (), "selector"),
        ("HAND OFF AUTO", (0, 2), (0,), "selector"),
        ("HAND OFF AUTO", (1,), (), "selector_closed"),
        ("OFF ON", (1,), (), "selector_left"),
        ("OFF ON", (0,), (), "selector_left_closed"),
        ("ON OFF", (0,), (0,), "selector_right"),
        ("ON OFF", (1,), (0,), "selector_right_closed"),
    ],
)
def test_the_symbol_says_which_position_is_drawn_and_whether_it_closes_the_contact(
    positions: str, closes: tuple[int, ...], springs: tuple[int, ...], symbol: str
) -> None:
    turn = Turn(tuple(positions.split()), closes, springs)
    assert turn.symbol == symbol
    assert symbol in symbols.NAMES


def test_three_positions_print_their_first_letters_when_no_two_are_the_same() -> None:
    assert Turn(("HAND", "OFF", "AUTO"), (0,)).marks == ("H", "O", "A")
    assert Turn(("HAND", "OFF", "HOLD"), (0,)).marks == ("HAND", "OFF", "HOLD")
    assert Turn(("OFF", "ON"), (1,)).marks == ("OFF", "ON")


@pytest.mark.parametrize("name", PRESETS)
@pytest.mark.parametrize("closed", ["", "_closed"])
def test_the_nc_side_is_drawn_in_the_other_state_with_the_lever_in_the_same_position(
    name: str, closed: str
) -> None:
    style = PRESETS[name]
    for way in ("", "_left", "_right"):
        other = "" if closed else "_closed"
        plain = symbols.symbol(f"selector{way}{closed}", 1, True, style)
        assert plain == symbols.symbol(f"selector{way}{other}", 1, False, style)


@pytest.mark.parametrize("nc", [False, True])
def test_the_us_selector_is_the_pushbutton_with_a_lever_in_place_of_the_rod(nc: bool) -> None:
    button, switch = (symbols.symbol(name, 1, nc) for name in ("pushbutton", "selector"))
    # The last line of a pushbutton is its push rod.
    assert switch.shapes[: len(button.shapes) - 1] == button.shapes[:-1]
    assert sum(isinstance(s, Circle) for s in switch.shapes) == 2


@pytest.mark.parametrize("name", PRESETS)
def test_the_lever_leans_to_the_drawn_position_and_points_up_at_the_middle_of_three(
    name: str,
) -> None:
    style = PRESETS[name]
    for symbol, way in (("selector_left", -1), ("selector", 0), ("selector_right", 1)):
        level = symbols.symbol(symbol, 1, False, WAYS["us" if name == "us" else "iec-level"])
        (head,) = [s for s in level.shapes if isinstance(s, Polygon) and s.fill]
        tip = head.points[0]
        across = tip[0] - level.width / 2
        assert across == pytest.approx(way * style.sizes.lever)


@pytest.mark.parametrize("name", PRESETS)
def test_one_lever_works_the_contacts_on_two_lines(name: str) -> None:
    sym = symbols.symbol("selector", 2, False, PRESETS[name])
    assert sum(isinstance(s, Polygon) for s in sym.shapes) == 1
    assert sum(isinstance(s, Line) and s.role == "link" for s in sym.shapes) >= 1
    assert sum(slot.name == "position" for slot in sym.slots) == 3


# ── Pages ──────────────────────────────────────────────────────────────

JOG = (
    'jog = Selector("SS3", "Conveyor drive one", positions="JOG OFF RUN", '
    'contacts="JOG RUN JOG_RUN", spring="JOG")'
)
LONG = (
    'long = Selector("SS4", positions=["FORWARD SLOW", "FULL STOP", "FAST REVERSE"], '
    'contacts=["FORWARD SLOW", "FAST REVERSE", "FULL STOP"], spring=["FAST REVERSE"])'
)
WIDE = 'wide = Selector("SS5", "Fan", positions="MANUAL AUTOMATIC", contacts="MANUAL AUTOMATIC")'
PAGES = {
    "one contact": (HOA, ["with wire(hoa.hand): load(R1)"]),
    "in series": (JOG, ["with wire(LS1.no, jog.jog_run, jog.jog_off): load(R1)"]),
    "in an or": (HOA, ["with wire(Or(hoa.hand, And(hoa.auto, LS1.no))): load(R1)"]),
    "two in an or": (JOG, ["with wire(LS1.no, Or(jog.jog, jog.run)): load(R1)"]),
    "two rows": (HOA, ["with wire(hoa.hand): load(R1)", "with wire(hoa.auto): load(R2)"]),
    "both sides": (MODE, ["with wire(mode): load(R1)", "with wire(mode.off): load(R2)"]),
    "long words": (
        LONG,
        [
            "with wire(long.forward_slow, LS1.no): load(R1)",
            "with wire(Or(long.fast_reverse, long.full_stop)): load(R2)",
        ],
    ),
    "wide words": (WIDE, ["with wire(LS1.no, Or(wide.manual, wide.manual[2])): load(R1)"]),
}


def texts_of(page: Page, tag: str) -> list[str]:
    """Return the texts that each glyph of device *tag* prints on *page*, in order."""
    glyphs = page.placed.grid.glyphs
    return [
        text.text
        for put in page.placed.puts
        if (index := getattr(page.placed.entries[put.entry].at, "glyph", None)) is not None
        and glyphs[index].device == tag
        for text in put.texts
    ]


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", PAGES)
def test_a_page_with_a_selector_checks_clean(name: str, way: str) -> None:
    declared, rows = PAGES[name]
    text = drawing(declared, *rows)
    assert of_switch(text) == []
    check_grid(text, WAYS[way])
    pages = package(built(text), WAYS[way])
    assert page_checks.silent_faults(pages) == []


@pytest.mark.parametrize("way", WAYS)
def test_each_contact_prints_the_positions_that_close_it(way: str) -> None:
    text = drawing(
        JOG,
        "with wire(jog.jog_run): load(R1)",
        "with wire(jog.off_run): load(R2)",
    )
    (page,) = package(built(text), WAYS[way]).pages
    texts = texts_of(page, "SS3")
    assert texts.count("SS3") == 2
    assert [texts.count(mark) for mark in "JOR"] == [2, 2, 2]
    assert texts.count("spring return from JOG") == 2
    assert [t for t in texts if t in ("JOG RUN", "OFF RUN")] == ["JOG RUN", "OFF RUN"]


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize(
    ("positions", "contact", "drawn"),
    [("JOG OFF RUN", "run", 1), ("OFF ON", "on", 0), ("ON OFF", "on", 1)],
)
def test_each_position_word_stands_on_its_own_side_of_the_lever(
    positions: str, contact: str, drawn: int, way: str
) -> None:
    words = positions.split()
    spring = ', spring="ON"' if positions == "ON OFF" else ""
    switch = f'hoa = Selector("SS1", positions="{positions}", contacts="{contact}"{spring})'
    (page,) = package(
        built(drawing(switch, f"with wire(hoa.{contact}): load(R1)")), WAYS[way]
    ).pages
    placed = page.placed
    at = {
        entry.at: put.texts[0]
        for put in placed.puts
        if isinstance((entry := placed.entries[put.entry]).at, AtSlot)
        and entry.at.name == "position"
    }
    texts = [text for _, text in sorted(at.items(), key=lambda item: item[0].line)]
    assert [text.text[0] for text in texts] == [word[0] for word in words]
    (index,) = {slot.glyph for slot in at}
    (head,) = [s for s in placed.glyphs[index].shapes if isinstance(s, Polygon) and s.fill]
    boxes = [fonts.box(text, WAYS[way]) for text in texts]
    middles = [(b.x + b.w / 2, b.y + b.h / 2) for b in boxes]
    # The first position is left of the last one on a level page, and above it on an upright one.
    along = 0 if WAYS[way].circuits == LEVEL else 1
    foot = [(a + b) / 2 for a, b in zip(*head.points[1:], strict=True)]
    # The base of the head of a leaning lever is off its middle, toward the drawn position.
    assert middles[0][along] < foot[along] < middles[-1][along]
    tip = head.points[0]
    assert min(range(len(words)), key=lambda i: math.dist(middles[i], tip)) == drawn


def test_a_type_of_a_shop_can_draw_a_selector_with_no_words() -> None:
    kind = 'class Knob(Device):\n    path = Contact(no=("1", "2"), symbol="selector_left")\n'
    text = drawing('knob = Knob("SS1")', "with wire(knob): load(R1)").replace(
        "L1, N =",
        f"from ferrule.device import Device\nfrom ferrule.parts import Contact\n{kind}L1, N =",
        1,
    )
    assert of_switch(text) == []
    check_grid(text)


def test_a_finding_of_a_switch_leaves_it_out_and_the_build_goes_on() -> None:
    text = drawing('hoa = Selector("SS1", positions="A B", contacts="C")', "load(R1)")
    assert "SS1" not in {d.tag for d in built(text).devices}
