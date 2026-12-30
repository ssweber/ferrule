"""The device pages of the docs site, which docs/gen_devices.py writes from docs/devices.toml."""

from __future__ import annotations

import ast
import importlib.util
import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any
from xml.etree import ElementTree

import pytest

import ferrule
from ferrule.fonts import text_width
from ferrule.hardware import automationdirect, generic
from ferrule.hardware.automationdirect import GCX3221_24
from ferrule.parts import Contact
from ferrule.style import PRESETS

DOCS = Path(__file__).parent.parent / "docs"
SCRIPT = DOCS / "gen_devices.py"

pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="the sdist has no docs")


@cache
def generator() -> ModuleType:
    """Return docs/gen_devices.py as a module."""
    spec = importlib.util.spec_from_file_location("gen_devices", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["gen_devices"] = module
    spec.loader.exec_module(module)
    return module


@cache
def entries() -> dict[str, Any]:
    """Return each entry of docs/devices.toml by its name, or nothing in the sdist."""
    if not SCRIPT.exists():
        return {}
    return {entry.name: entry for page in generator().read() for entry in page.entries}


@cache
def drawn(name: str) -> Any:
    """Return the entry *name* with its pictures. It raises when the drawing has a warning."""
    return generator().draw(entries()[name])


def pictures(name: str) -> Iterator[tuple[str, Any, set[str]]]:
    """Yield each picture of the entry *name*, with the code of its row and the pins of its line."""
    each = drawn(name)
    for shown in each.rows:
        for picture in shown.pictures:
            yield f"{shown.row.code} in {picture.style}", picture, pins_of(shown)
    if each.whole:
        yield "the box", each.whole, set()


def printed(picture: Any) -> list[str]:
    """Return the texts that *picture* prints."""
    return ["".join(node.itertext()) for node in svg_of(picture).iter("text")]


def svg_of(picture: Any) -> ElementTree.Element:
    """Return the SVG file of *picture* as XML."""
    return ElementTree.fromstring(picture.text.replace(' xmlns="http://www.w3.org/2000/svg"', ""))


def reach(node: ElementTree.Element, style: str) -> tuple[list[float], list[float]]:
    """Return the x and the y values that a shape or a text of an SVG file reaches."""

    def at(*names: str) -> list[float]:
        return [float(node.attrib[name]) for name in names]

    match node.tag:
        case "line":
            return at("x1", "x2"), at("y1", "y2")
        case "rect":
            (x, y), (w, h) = at("x", "y"), at("width", "height")
            return [x, x + w], [y, y + h]
        case "circle":
            (x, y), (r,) = at("cx", "cy"), at("r")
            return [x - r, x + r], [y - r, y + r]
        case "polygon" | "polyline":
            points = [float(each) for each in re.split(r"[ ,]+", node.attrib["points"])]
            return points[::2], points[1::2]
        case "path":
            # Each command ends at its last two numbers. The bow of an arc is not measured.
            ends = [
                [float(each) for each in part.split()[-2:]]
                for part in re.split("[A-Z]", node.attrib["d"])
                if part.strip()
            ]
            return [x for x, _ in ends], [y for _, y in ends]
        case "text":
            (x, y), role = at("x", "y"), node.attrib["class"].split()[0]
            wide = text_width("".join(node.itertext()), role, PRESETS[style])  # ty: ignore[invalid-argument-type]
            left = {"middle": x - wide / 2, "end": x - wide}.get(node.get("text-anchor", ""), x)
            return [left, left + wide], [y]
    raise AssertionError(f"the test can't measure a <{node.tag}>")


def past_a_lead(root: ElementTree.Element, style: str) -> list[dict[str, str]]:
    """Return the shapes that lie past the free end of a line, where only a neighbor can be."""
    nodes = [node for node in root.iterfind("g//*") if node.tag not in ("g", "text")]
    boxes = [(min(xs), min(ys), max(xs), max(ys)) for xs, ys in (reach(n, style) for n in nodes)]
    found = []
    for line, node in enumerate(nodes):
        if node.get("class") != "line" or node.tag != "line":
            continue
        a, b = ((float(node.attrib[f"x{n}"]), float(node.attrib[f"y{n}"])) for n in "12")
        for (x, y), (x0, y0) in ((a, b), (b, a)):
            others = [(nodes[n].attrib, box) for n, box in enumerate(boxes) if n != line]
            if any(
                left - 0.1 <= x <= right + 0.1 and top - 0.1 <= y <= foot + 0.1
                for _, (left, top, right, foot) in others
            ):
                continue
            found += [
                about
                for about, (left, top, right, foot) in others
                if (x0 < x < right - 0.1)
                or (left + 0.1 < x < x0)
                or (y0 < y < foot - 0.1)
                or (top + 0.1 < y < y0)
            ]
    return found


def test_every_type_has_an_entry() -> None:
    gen = generator()
    pages = gen.read()
    gen.check_coverage(pages)
    short = [replace(page, entries=page.entries[1:]) for page in pages]
    with pytest.raises(gen.Mistake, match="no entry for .*Breaker"):
        gen.check_coverage(short)


@pytest.mark.parametrize("name", entries())
def test_pictures(name: str) -> None:
    """Each picture holds the whole symbol of its own device, and nothing of another one.

    It prints each pin that its line of the table names, and no other one but those in `OTHER_PINS`.
    """
    gen = generator()
    entry = entries()[name]
    assert len(drawn(name).rows) == len(entry.parts)
    if not entry.rows:
        return
    built = ferrule.build(ferrule.record(Path(f"{name}.py"), source=entry.source))
    devices = {each.tag: each.description for each in built.devices}
    for where, picture, pins in pictures(name):
        root = svg_of(picture)
        _, _, width, height = (float(each) for each in root.attrib["viewBox"].split())
        part = root.find("g")
        assert part is not None
        # The margin is there so that a line keeps its whole width at the edge.
        edge = gen.MARGIN / 2
        for node in (each for each in part.iter() if each.tag != "g"):
            xs, ys = reach(node, picture.style)
            assert edge <= min(xs) and max(xs) <= width - edge, f"{where}: {node.attrib} is cut off"
            assert edge <= min(ys) and max(ys) <= height - edge, (
                f"{where}: {node.attrib} is cut off"
            )
        # The figure of a box has one device, and its lines end at different places.
        if not where.startswith("the box"):
            assert not past_a_lead(root, picture.style), f"{where}: a neighbor shows"
        texts = set(printed(picture))
        own = {picture.device}
        if name == "MechInterlock":  # Its picture is of the two contactors that it is mounted on.
            own = {tag for held in built.interlocks for tag in held.hosts}
        others = {text for tag in devices.keys() - own for text in (tag, devices[tag])}
        assert not (others - {"", devices.get(picture.device)}) & texts, (
            f"{where}: another device shows"
        )
        if picture.device in devices and "relays" not in entry.options:
            assert any(re.split("[:-]", text)[0] == picture.device for text in texts), where
        assert pins <= words_of(texts), where
        if picture is not drawn(name).whole:
            marks = {"".join(node.itertext()) for node in root.iterfind(".//text[@class='pin']")}
            more = {mark for mark in marks if not words_of([mark]) & pins} - {picture.device}
            assert more <= OTHER_PINS.get(name, set()), f"{where}: {more} is not in its line"


def words_of(texts: Iterable[str]) -> set[str]:
    """Return each word of *texts*. A text can hold more than a pin, such as "SR1:S21", "TB1-5" or "1 BN"."""
    words = {word for text in texts for word in re.split(r"[:\s]", text)}
    return words | {word.partition("-")[2] for word in words}


OTHER_PINS = {
    "Transformer": {"X1", "X2"},  # The secondary, which has a line of its own.
    "Motor": {"PE"},
    "Potentiometer": {"2"},  # The wiper, which has a line of its own.
    # The lead that lands on the `ret=` of the row.
    "Sensor": {"BU"},
    "Cordset": {"3 BU"},
    "Extension": {"3 BU"},
    # The letters of the positions.
    "Selector": {"H", "O", "A"},
}
"""The pins that a picture prints beside those that its line of the table names."""


def pins_of(shown: Any) -> set[str]:
    """Return each pin that a line of a table names, such as "1L1" and "2T1" for "1L1-2T1"."""
    lines = shown.pins.split(", ") if shown.pins else []
    ends = [line.split(" to ") if " to " in line else re.split(r"\b-\b", line) for line in lines]
    return {pin for line in ends for pin in line}


def test_a_wrong_entry_stops_the_script() -> None:
    gen = generator()
    entry = entries()["Contactor"]
    no_aux = {key: text for key, text in entry.options.items() if key != "aux"}
    for wrong, message in (
        (replace(entry, options=no_aux), "no line explains its options aux"),
        (replace(entry, options={**entry.options, "color": "The color"}), "explains color"),
        (replace(entry, parts=entry.parts[1:]), "no line explains its parts coil"),
        (replace(entry, told=("coil",)), "told has coil"),
        (replace(entry, parts=(gen.Row("wire(other)", ""),)), "no row of its drawing"),
        (replace(entry, setup=entry.setup + '\nhorn = Horn("LT1")'), "its drawing has a finding"),
        (replace(entry, declare=entry.declare + "#" * 100), "longer than"),
        (replace(entry, name="Contacter"), "ferrule has no such name"),
    ):
        with pytest.raises(gen.Mistake, match=message):
            gen.draw(wrong)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ('text = " "', "Fuse: text has an empty text"),
        ('text = "A fuse."\nnote = " "', "Fuse: note has an empty text"),
        (
            'text = "A fuse."\nparts = { "wire(fuse)" = "" }',
            r"Fuse: wire\(fuse\) has an empty text",
        ),
        ('text = "A fuse."\noptions = { poles = "" }', "Fuse: poles has an empty text"),
        ("rows = ''", "Fuse: it has no text and no like"),
    ],
)
def test_an_empty_text_stops_the_script(tmp_path: Path, body: str, message: str) -> None:
    gen = generator()
    file = tmp_path / "devices.toml"
    head = '[[page]]\nslug = "power"\ntitle = "Power"\ntext = "Fuses."\n[page.device.Fuse]\n'
    file.write_text(head + body, encoding="utf-8")
    with pytest.raises(gen.Mistake, match=message):
        gen.read(file)


def test_a_part_with_more_than_its_generic_type(monkeypatch: pytest.MonkeyPatch) -> None:
    """The entry of a maker's part explains what the entry of its generic type doesn't."""
    gen = generator()
    both = {name: drawn(name) for name in ("GCX3221_24", "Pushbutton")}
    gen.check_likes(both)
    first = both["GCX3221_24"]

    def check(**changes: Any) -> None:
        entry = replace(first.entry, covers=(), **changes)
        gen.check_likes({**both, "GCX3221_24": replace(first, entry=entry)})

    @dataclass(kw_only=True, eq=False)
    class Guarded(GCX3221_24):
        guard = Contact(no=("91", "92"))

    @dataclass(kw_only=True, eq=False)
    class Painted(GCX3221_24):
        guard_color: str = ""

    for made in (Guarded, Painted):
        made.__name__ = "GCX3221_24"
    monkeypatch.setattr(automationdirect, "GCX3221_24", Guarded)
    with pytest.raises(gen.Mistake, match="no line explains its parts guard"):
        check()
    check(told=(*first.entry.told, "guard"))
    monkeypatch.setattr(automationdirect, "GCX3221_24", Painted)
    with pytest.raises(gen.Mistake, match="no line explains its options guard_color"):
        check()
    check(options={"guard_color": "The color of the guard"})


def test_pages(tmp_path: Path) -> None:
    """Every link between the pages has a target, and every picture is on a page."""
    gen = generator()
    pages = gen.read()
    paths = gen.generate(tmp_path, pages, "# Devices")
    texts = {path.name: path.read_text(encoding="utf-8") for path in paths}
    assert set(texts) == {"index.md", *(f"{page.slug}.md" for page in pages)}
    heads = {name: set(re.findall(r"^## (\w+)$", text, re.M)) for name, text in texts.items()}
    assert set.union(*heads.values()) == set(entries())
    for name, text in texts.items():
        for file, anchor in re.findall(r"\]\(([\w-]+\.md)?#(\w+)\)", text):
            assert anchor in {head.lower() for head in heads[file or name]}, f"{name}: {anchor}"
        for file, anchor in re.findall(r"\(\.\./([\w/-]+\.md)#([\w-]+)\)", text):
            titles = re.findall(r"^#+ (.+)$", (DOCS / file).read_text(encoding="utf-8"), re.M)
            slugs = {re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-") for title in titles}
            assert anchor in slugs, f"{name}: {file} has no heading {anchor}"
    shipped = {*generic.__all__, *automationdirect.__all__}
    for name in texts.keys() - {"index.md"}:
        blocks = re.findall(r"```python\n(.*?)```", texts[name], re.S)
        nodes = [node for block in blocks for node in ast.walk(ast.parse(block))]
        given = {
            each.name for node in nodes if isinstance(node, ast.ImportFrom) for each in node.names
        }
        used = {node.id for node in nodes if isinstance(node, ast.Name)} & shipped
        assert used <= given, f"{name}: no line imports {used - given}"
    shown = {file for text in texts.values() for file in re.findall(r"\(images/([^)]+)\)", text)}
    assert shown == {path.name for path in (tmp_path / "devices" / "images").iterdir()}
