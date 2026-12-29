"""Standalone and operator-mounted indicators use the same lamp."""

from pathlib import Path

import pytest
from test_build import build_all, caret_text
from test_pushbuttons import HEAD, drawing, parts, problems
from test_strips import wires

from ferrule.grid.page import package
from ferrule.scene import Circle, Line, Text
from ferrule.style import PRESETS
from ferrule.symbols import symbol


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
