"""Standalone and operator-mounted indicators use the same lamp."""

from dataclasses import replace
from pathlib import Path

import pytest
from test_build import build_all, caret_text
from test_pushbuttons import HEAD, drawing, parts, problems
from test_strips import wires

from ferrule.built import BuiltProject
from ferrule.flow import LEVEL, UPRIGHT, Flow
from ferrule.grid.layers import AtSlot
from ferrule.grid.overlaps import overlaps
from ferrule.grid.page import package
from ferrule.scene import Circle, Line, Text
from ferrule.style import PRESETS, Style
from ferrule.symbols import NAMES, symbol
from ferrule.under import LAMP_TEXTS


@pytest.mark.parametrize(
    ("color", "letter"),
    [
        (None, ""),
        ("clear", ""),
        ("red", "R"),
        (" Green ", "G"),
        ("amber", "A"),
        ("yellow", "Y"),
        ("white", "W"),
        ("blue", "B"),
        ("g", "G"),
    ],
)
def test_a_pilot_lights_on_x1_x2_and_only_the_us_ring_shows_color(
    tmp_path: Path, color: str | None, letter: str
) -> None:
    option = "" if color is None else f", color={color!r}"
    text = drawing(f'    PL1 = PilotLight("PL1"{option})\n', "        load(PL1)\n")
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    assert wires(built) == {("L1", "PL1:X1", "L1"), ("N", "PL1:X2", "N")}
    pins, name = parts(built, "PL1")["lamp"]
    assert pins == ("X1", "X2")
    us, iec = PRESETS["us"], PRESETS["iec"]
    shapes = symbol(name, style=us).shapes
    assert [s.text for s in shapes if isinstance(s, Text)] == list(letter)
    (ring,) = [s for s in shapes if isinstance(s, Circle)]
    rays = [s for s in shapes if isinstance(s, Line) and s.y1 != s.y2]
    assert len(rays) == 4
    assert {(s.x2 > ring.cx, s.y2 > ring.cy) for s in rays} == {
        (False, False),
        (False, True),
        (True, False),
        (True, True),
    }
    for ray in rays:
        assert abs(ray.x2 - ray.x1) == pytest.approx(abs(ray.y2 - ray.y1))
        assert (ray.x1 - ring.cx) ** 2 + (ray.y1 - ring.cy) ** 2 > ring.r**2
    assert symbol(name, style=iec) == symbol("lamp", style=iec)


CODES = [
    ("red", "RD"),
    ("r", "RD"),
    (" Green ", "GN"),
    ("yellow", "YE"),
    ("blue", "BU"),
    ("white", "WH"),
    ("amber", "AMBER"),
    ("a", "AMBER"),
    # The US symbol has no letter for these.
    ("orange", "ORANGE"),
    (" clear ", "CLEAR"),
    ("GN", "GN"),
    # These state no color.
    (None, None),
    ("", None),
    ("  ", None),
]
"""What a drawing states as the color of a lamp, and what an IEC page prints for it."""

FLOWS = [LEVEL, UPRIGHT]


def under_lamp(built: BuiltProject, style: Style, tag: str = "PL1") -> list[str]:
    """Return the lines that the lamp of device *tag* prints in the slot of its description."""
    pages = package(built, style)
    assert not pages.findings
    (found,) = [
        [
            " ".join(text.text for text in put.texts)
            for put in page.placed.puts
            if isinstance(at := page.placed.entries[put.entry].at, AtSlot)
            and (at.glyph, at.name) == (index, "description")
        ]
        for page in pages.pages
        for index, glyph in enumerate(page.placed.grid.glyphs)
        if glyph.device == tag and (glyph.symbol or "").startswith("lamp")
    ]
    return found


@pytest.mark.parametrize("flow", FLOWS, ids=["level", "upright"])
@pytest.mark.parametrize(("color", "code"), CODES)
def test_an_iec_page_prints_the_color_of_a_lamp_under_its_description(
    tmp_path: Path, color: str | None, code: str | None, flow: Flow
) -> None:
    option = "" if color is None else f", color={color!r}"
    text = drawing(
        '    R1 = ControlRelay("R1")\n'
        f'    PL1 = PilotLight("PL1", "Pump runs"{option})\n'
        f'    PB1 = Pushbutton("PB1", "Start", contacts="NO", lamp=True{option})\n',
        "        with wire(PB1): load(R1)\n"
        "        with wire(R1): load(PB1.lamp)\n"
        "        load(PL1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    codes = [] if code is None else [code]
    iec, us = (replace(PRESETS[name], circuits=flow, border="zones") for name in ("iec", "us"))
    assert under_lamp(built, iec) == ["Pump runs", *codes]
    assert under_lamp(built, iec, "PB1") == ["Start", *codes]
    assert under_lamp(built, us) == ["Pump runs"]
    assert under_lamp(built, us, "PB1") == ["Start"]


@pytest.mark.parametrize("flow", FLOWS, ids=["level", "upright"])
def test_a_line_break_in_a_description_starts_a_new_line(tmp_path: Path, flow: Flow) -> None:
    """Both lines are short, so only the line break can part them."""
    text = drawing('    PL1 = PilotLight("PL1", "Oil\\nat 40")\n', "        load(PL1)\n")
    _, built = build_all(tmp_path, text)
    style = replace(PRESETS["us"], circuits=flow, border="zones")
    puts = [put for page in package(built, style).pages for put in page.placed.puts]
    assert ["Oil", "at 40"] in [[text.text for text in put.texts] for put in puts]


def test_a_lamp_with_no_description_prints_its_color_alone(tmp_path: Path) -> None:
    text = drawing('    PL1 = PilotLight("PL1", color="green")\n', "        load(PL1)\n")
    _, built = build_all(tmp_path, text)
    assert under_lamp(built, PRESETS["iec"]) == ["GN"]


def test_a_lamp_whose_class_writes_the_symbol_prints_the_color_of_the_symbol(
    tmp_path: Path,
) -> None:
    text = (
        HEAD + "from ferrule.device import Device\n"
        "from ferrule.parts import Load\n"
        "class Beacon(Device):\n"
        '    lamp = Load("1", Return("2"), symbol="lamp_R")\n'
        "with MAIN:\n"
        '    PL1 = Beacon("PL1", "Jam")\n'
        'with Sheet("S"):\n'
        "    with power(L1, ret=N): load(PL1)\n"
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    assert under_lamp(built, PRESETS["iec"]) == ["Jam", "RD"]
    assert under_lamp(built, PRESETS["us"]) == ["Jam"]


@pytest.mark.parametrize("flow", FLOWS, ids=["level", "upright"])
def test_the_color_of_each_lamp_has_room_on_a_crowded_page(tmp_path: Path, flow: Flow) -> None:
    tags = [f"PL{n}" for n in range(1, 31)]
    colors = ["green", "amber", "a very long name of a color"]
    lamps = "".join(
        f'    {tag} = PilotLight("{tag}", "Filter {tag} almost full", color="{colors[n % 3]}")\n'
        for n, tag in enumerate(tags)
    )
    _, built = build_all(
        tmp_path, drawing(lamps, "".join(f"        load({tag})\n" for tag in tags))
    )
    assert problems(built) == []
    pages = package(built, replace(PRESETS["iec"], circuits=flow))
    # One block with 30 rows is longer than a page.
    assert {f.code for f in pages.findings} == {"block-split-between-rows"}
    found = [page.placed for page in pages.pages]
    printed = [text.text for placed in found for put in placed.puts for text in put.texts]
    assert (printed.count("GN"), printed.count("AMBER")) == (10, 10)
    for placed in found:
        assert not overlaps(placed)


def test_push_to_test_keeps_both_contacts_and_lamp_under_one_tag(tmp_path: Path) -> None:
    text = drawing(
        '    PL1 = Pushbutton("PL1", contacts="NO NC", lamp=True, color="red")\n'
        '    CR1 = ControlRelay("CR1").spare("contact")\n',
        "        with wire(PL1): load(PL1.lamp)\n        with wire(PL1.contact[2].nc): load(CR1)\n",
    )
    _, built = build_all(tmp_path, text)
    assert problems(built) == []
    assert parts(built, "PL1") == {
        "lamp": (("X1", "X2"), "lamp_R"),
        "contact[1]": (("13", "14"), "pushbutton"),
        "contact[2]": (("21", "22"), "pushbutton"),
    }
    for preset in ("us", "iec"):
        assert not package(built, PRESETS[preset]).findings


def declared(types: str, device: str) -> str:
    """Return a drawing with the classes *types* and the one device *device*, tagged PL1."""
    head = HEAD + "from ferrule.parts import Load, Pin\n"
    return f"{head}{types}with MAIN:\n    PL1 = {device}.spare()\n"


IN_BODY = "class Mine(PilotLight):\n    lamp = Load({})\n"
IN_DEFINE = (
    "class Mine({}):\n"
    "    def define(self):\n"
    "        return super().define() | {{'lamp': Load('X1', Return('X2'), tolerance=0.1)}}\n"
)
BUTTON = 'Mine("PL1", contacts="NO", lamp=True'


@pytest.mark.parametrize(
    ("types", "device"),
    [
        (IN_BODY.format('"X1", Return("X2"), symbol="lamp", tolerance=0.1'), 'Mine("PL1"'),
        (IN_BODY.format('"X1", Return("X2"), tolerance=0.1'), 'Mine("PL1"'),
        (IN_BODY.format('"X1", Return("X2"), symbol="lamp_R"'), 'Mine("PL1"'),
        (IN_DEFINE.format("PilotLight"), 'Mine("PL1"'),
        (IN_DEFINE.format("Pushbutton"), BUTTON),
        (IN_DEFINE.format("EStop"), BUTTON),
    ],
    ids=["body", "body-no-symbol", "body-letter", "define", "button", "estop"],
)
def test_a_class_that_states_the_lamp_again_shows_the_color(
    tmp_path: Path, types: str, device: str
) -> None:
    for option, name in [(', color="green"', "lamp_G"), (', color="clear"', "lamp"), ("", "lamp")]:
        _, built = build_all(tmp_path, declared(types, device + option + ")"))
        assert problems(built) == []
        assert parts(built, "PL1")["lamp"] == (("X1", "X2"), name)


def test_a_class_that_states_x2_again_keeps_x1_first(tmp_path: Path) -> None:
    types = 'class Mine(PilotLight):\n    x2 = Pin("X2", wires=1)\n'
    _, built = build_all(tmp_path, declared(types, 'Mine("PL1", color="red")'))
    assert parts(built, "PL1")["lamp"] == (("X1", "X2"), "lamp_R")


@pytest.mark.parametrize(
    ("types", "device", "caret"),
    [
        ("", 'PilotLight("PL1", color=5)', 'PL1 = PilotLight("PL1", color=5)'),
        (
            "",
            'Pushbutton("PL1", contacts="NO", lamp=True, color=5)',
            'PL1 = Pushbutton("PL1", contacts="NO", lamp=True, color=5)',
        ),
        ("class Mine(PilotLight, color=5): pass\n", 'Mine("PL1")', "class Mine"),
    ],
    ids=["light", "button", "class-line"],
)
def test_a_color_that_is_not_text_is_a_finding_and_the_ring_is_empty(
    tmp_path: Path, types: str, device: str, caret: str
) -> None:
    text = declared(types, device)
    _, built = build_all(tmp_path, text)
    (found,) = built.findings
    assert (found.code, found.level, found.frames[0].label) == (
        "text-value",
        "error",
        "5 is not text",
    )
    assert found.hint == 'write the text in quotes, such as color="..."'
    assert text.splitlines()[found.where.line - 1].strip().startswith(caret)
    assert caret_text(found) == "color=5"
    assert parts(built, "PL1")["lamp"] == (("X1", "X2"), "lamp")


@pytest.mark.parametrize("kind", ["GCX3221_24", "GCX3221_120", "GCX3226_24", "GCX3226_120"])
def test_each_gcx_mushroom_shows_a_red_lamp(tmp_path: Path, kind: str) -> None:
    # plastic22mmmush.pdf, tPIL-10: the Color cell of each part is "Red".
    types = f"from ferrule.hardware.automationdirect import {kind}\n"
    _, built = build_all(tmp_path, declared(types, f'{kind}("PL1")'))
    assert problems(built) == []
    assert parts(built, "PL1")["lamp"] == (("X1", "X2"), "lamp_R")


def test_each_lamp_that_names_a_color_has_a_text_for_an_iec_page() -> None:
    """A new `lamp_` name without one would print no color, and nothing would say so."""
    assert {name for name in NAMES if name.startswith("lamp_")} == set(LAMP_TEXTS)
