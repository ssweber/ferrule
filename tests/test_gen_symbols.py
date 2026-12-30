"""The page of the docs site with every symbol, which docs/gen_symbols.py writes."""

from __future__ import annotations

import importlib
import re
from dataclasses import replace
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import ferrule
from ferrule import symbols
from ferrule.style import PRESETS
from ferrule.symbols import NAMES

DOCS = Path(__file__).parent.parent / "docs"

pytestmark = pytest.mark.skipif(
    not (DOCS / "gen_symbols.py").exists(), reason="the sdist has no docs"
)


@cache
def generator() -> ModuleType:
    """Return docs/gen_symbols.py as a module. The sdist has no such file."""
    return importlib.import_module("gen_symbols")


@cache
def content() -> tuple[Any, dict[str, Any], Any]:
    """Return the device pages, the content of symbols.toml, and what their drawings show."""
    gen = generator()
    pages, given = gen.gen_devices.read(), gen.read()
    return pages, given, gen.find(pages, given)


@cache
def made() -> dict[str, tuple[str, Any, Any]]:
    """Return the title of the group, the name and the card of each name of the page."""
    sections = generator().sections(*content())
    cards = [(section, card) for section in sections for card in section.cards]
    listed = [
        (name.name, (section.title, name, card)) for section, card in cards for name in card.names
    ]
    assert len(listed) == len(dict(listed)), "a name is on the page twice"
    return dict(listed)


def test_every_name_is_on_the_page_once(tmp_path: Path) -> None:
    path = generator().generate(tmp_path)
    text = path.read_text(encoding="utf-8")
    assert sorted(re.findall(r"\{ #(\w+) \}", text)) == sorted(NAMES)
    shown = re.findall(r"\(images/([^)]+)\)", text)
    assert sorted(shown) == sorted(each.name for each in (tmp_path / "devices/images").iterdir())
    pages, _, _ = content()
    home = {entry.name.lower(): f"{page.slug}.md" for page in pages for entry in page.entries}
    links = re.findall(r"\]\((\w+\.md|[\w-]+\.md)#(\w+)\)", text)
    assert links
    assert [link for link in links if home.get(link[1]) != link[0]] == []


def test_a_name_with_no_drawing_stops_the_script() -> None:
    gen = generator()
    with pytest.raises(
        gen.Mistake,
        match=r"^laser: no drawing .* Add a \[\[drawing\]\] .* names=.* page=.* device=",
    ):
        gen.sections(*content(), names=NAMES | {"laser"})


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            {"names": {"motor": "", "lamp": ""}},
            "^lamp: symbols.toml must put a symbol on the page once",
        ),
        ({"page": "motors"}, "^motor: symbols.toml must put a symbol on the page once"),
    ],
)
def test_a_drawing_that_loses_or_repeats_a_name_stops_the_script(
    change: dict[str, Any], message: str
) -> None:
    gen = generator()
    pages, given, found = content()
    first, *others = given["drawing"]
    assert list(first["names"]) == ["motor"]
    with pytest.raises(gen.Mistake, match=message):
        gen.sections(pages, {**given, "drawing": [first | change, *others]}, found)


def test_a_name_that_no_row_draws_stops_the_script() -> None:
    gen = generator()
    pages, given, found = content()
    glyphs = {name: glyph for name, glyph in found.glyphs.items() if name != "shielded_cable"}
    with pytest.raises(gen.Mistake, match="^shielded_cable: no row draws this symbol"):
        gen.sections(pages, given, replace(found, glyphs=glyphs))


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            'names = { laser = "x" }',
            r"of laser has no title= and no text=\. A drawing with no page=",
        ),
        ('page = "loads"\nnames = { laser = "x" }\nrows = "x"', r"of laser has no device=\.$"),
        ('page = "loads"', r"of number 1 has no names=\.$"),
    ],
)
def test_a_drawing_that_lacks_a_key_stops_the_script(
    tmp_path: Path, text: str, message: str
) -> None:
    gen = generator()
    file = tmp_path / "symbols.toml"
    file.write_text(f"[[drawing]]\n{text}\n", encoding="utf-8")
    with pytest.raises(gen.Mistake, match=message):
        gen.read(file)


@pytest.mark.parametrize(
    ("base", "arguments", "part", "name"),
    [
        ("PilotLight", 'color="red"', "lamp = Load('1', Return('2'), symbol={})", "lamp_R"),
        (
            "TimerRelay",
            'on_delay="5 s"',
            "coil = Load('1', Return('2'), symbol={})",
            "on_delay_coil",
        ),
        (
            "Selector",
            'positions="OFF ON", contacts="ON"',
            "contact = Contact(no=('1', '2'), symbol={})",
            "selector_left",
        ),
    ],
)
def test_only_a_type_based_on_device_must_write_a_name_that_a_type_picks(
    base: str, arguments: str, part: str, name: str
) -> None:
    """The groups for lamps, timers and selector switches say so."""
    gen = generator()

    def drawn(declare: str) -> set[str]:
        source = gen.Entry("Own", declare=declare, rows="pass").source
        (device,) = ferrule.record(Path("own.py"), source=source).devices
        return {device.symbol_of(each) for each in device.parts}

    assert name in drawn(f"class Own({base}): pass\nown = Own('X1', {arguments})")
    own = "from ferrule.device import Device\nfrom ferrule.parts import Contact, Load\nclass Own(Device):\n    {}\nown = Own('X1')"
    assert drawn(own.format(part.format(repr(name)))) == {name}
    plain = drawn(own.format(part.replace(", symbol={}", "")))
    assert plain <= {"coil", "contact"}
    text = next(each["text"] for each in content()[1]["drawing"] if name in each["names"])
    assert f'base on `Device`, write the name yourself, as in `symbol="{name}"`' in text


def test_a_name_that_ferrule_does_not_have_stops_the_script() -> None:
    gen = generator()
    with pytest.raises(gen.Mistake, match=r"^symbols.toml has motor, and ferrule has no such"):
        gen.sections(*content(), names=NAMES - {"motor"})


@pytest.mark.parametrize(
    ("name", "title", "types"),
    [
        ("breaker", "[Protection and power](power.md)", ["Breaker"]),
        # A type that the drawing makes from a base class counts for the base class.
        ("motor", "[Buttons and motor control](motor-control.md)", ["Motor"]),
        (
            "coil",
            "[Relays and timers](relays.md)",
            ["Contactor", "ControlRelay", "IgnitionControl"],
        ),
        ("hmi", "Boxes", ["HMI"]),
        # A maker's part has a link when its generic type draws another symbol.
        ("mushroom", "[Buttons and motor control](motor-control.md)", ["EStop", "GCX3221_24"]),
        ("lamp_R", "Lamps with a color", ["Pushbutton", "EStop", "PilotLight"]),
        ("off_delay_contact", "Timers", ["TimerBlock", "TimerRelay"]),
        ("selector_right", "Selector switches", ["Selector"]),
        ("terminal", "Strips and cables", ["Strip"]),
        ("shielded_cable", "Strips and cables", ["Cable"]),
        ("path", "Parts with no `symbol=`", ["Through"]),
    ],
)
def test_a_name_links_to_the_types_that_draw_it(name: str, title: str, types: list[str]) -> None:
    found, each, _ = made()[name]
    assert found == title
    assert [re.findall(r"`(\w+)`", link)[0] for link in each.links] == types


@pytest.mark.parametrize("name", sorted(NAMES))
def test_each_picture_has_the_ink_of_the_symbol(name: str) -> None:
    """Each name has a picture in each look, and one more for a normally closed side.

    A selector switch has a name of its own for each side. The names that share a card draw the
    same.
    """
    _, _, card = made()[name]
    for style, pictures in card.pictures.items():
        look = PRESETS[style]
        entry = symbols.entry(name, look.symbol_set)
        assert len(pictures) == 1 + (entry.nc and not name.startswith("selector"))
        assert len({picture.text for picture in pictures}) == len(pictures)
        assert all(entry is symbols.entry(each.name, look.symbol_set) for each in card.names)


def test_the_page_says_what_a_part_with_no_symbol_draws() -> None:
    defaults = generator().defaults()
    text = content()[1]["defaults"]["text"]
    said = dict(re.findall(r"`(\w+)`(?: with no `symbol=`)? is an? `(\w+)`", text))
    assert said == {kind: defaults[kind] for kind in ("Load", "Contact", "Window")}
    others = {name for kind, name in defaults.items() if kind not in said}
    assert {name for name, (title, _, _) in made().items() if title.startswith("Parts")} == others
