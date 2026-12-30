"""Write the page of the docs site that shows every symbol, in `us` and in `iec`.

The page has each name of `ferrule.symbols.NAMES` once. The drawings of the device pages
(`docs/devices.toml`) show which device types use a symbol, and how many lines it has there. A
symbol that none of these drawings has needs a drawing in `docs/symbols.toml`. The script stops when
it finds a symbol in neither file. Run it after `gen_devices.py`, which empties the folder of the
page.

`symbols.toml` has these keys:

- `index` is the text at the top of the page.
- `boxes` and `defaults` each have a `title` and a `text`. They are groups whose names the script
  finds: the boxes, and the names that a part has when its type writes no `symbol=`.
- `notes` has a few words about a symbol, by its name.
- Each `drawing` has `names`, with a few words about each symbol. It is a group of names that
  ferrule picks, with a `title` and a `text`. Or `page` names a device page, and the names go to the
  group of that page. The other keys draw the symbols that `devices.toml` doesn't. `device` is the
  type, and `declare`, `rows`, `setup`, `rest` and `outside` are as in `gen_devices.py`.
"""

from __future__ import annotations

import argparse
import inspect
import tomllib
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import gen_devices
from gen_devices import STYLES, Entry, Mistake, PageData, Picture, Site, cropped, types_of

import ferrule
from ferrule import parts, symbols
from ferrule.grid.cells import Glyph
from ferrule.grid.page import package
from ferrule.grid.symbol import symbol
from ferrule.scene import Group
from ferrule.style import PRESETS
from ferrule.symbols import ANSI, NAMES, SYMBOLS

DATA = Path(__file__).with_name("symbols.toml")
SLUG = "symbols"
SCALE = 1.6
"""The pixels on the site for one point of a drawing. The device pages have more."""
FEW = 3
"""The most device types that stand under a name. A longer list opens with a click."""
CODE = ("declare", "rows", "setup", "rest", "outside")
"""The keys of a drawing that `gen_devices.Entry` has too."""


@dataclass
class Found:
    """What the drawings show about the symbols.

    `types` has the types of the devices that draw a symbol, by its name. `glyphs` has the glyph of
    each symbol with the fewest lines.
    """

    types: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    glyphs: dict[str, Glyph] = field(default_factory=dict)

    def add(self, entry: Entry) -> None:
        """Build the drawing of *entry* and add the symbols in it."""
        project = ferrule.record(Path(f"{entry.name}.py"), source=entry.source)
        built = ferrule.build(project)
        pages = package(built, PRESETS[STYLES[0]])
        for wrong in (each for each in (*built.findings, *pages.findings) if each.level != "info"):
            raise Mistake(f"{entry.name}: its drawing has a finding.\n{wrong}")
        # The entry of a base class, such as `PlcModule`, declares a class of its own.
        own = types_of(entry)
        for rec in project.devices:
            for name in rec.parts:
                self.types[rec.symbol_of(name)].add(entry.name if rec.type in own else rec.type)
        kinds = {each.tag: "Strip" for each in built.strips}
        kinds |= {each.tag: "Cable" for each in built.cables}
        for glyph in (each for page in pages.pages for each in page.placed.grid.glyphs):
            if glyph.symbol is None:
                continue
            # The core of a pre-made cable has the tag of the strip that the cable plugs into.
            if glyph.device in kinds and glyph.cable is None:
                self.types[glyph.symbol].add(kinds[glyph.device])
            least = self.glyphs.get(glyph.symbol)
            if least is None or glyph.lines < least.lines:
                self.glyphs[glyph.symbol] = replace(glyph, plugs=())


@dataclass(frozen=True)
class Name:
    """A name, with a link to each device type or kind of part that draws it, and what else stands under it."""

    name: str
    links: Sequence[str]
    words: Sequence[str]


@dataclass(frozen=True)
class Card:
    """The names that draw the same, and their pictures by style."""

    names: Sequence[Name]
    pictures: Mapping[str, Sequence[Picture]]


@dataclass(frozen=True)
class Section:
    """A heading of the page, with its title and its text in Markdown, and the cards under it."""

    title: str
    text: str
    cards: Sequence[Card]


def read(file: Path = DATA) -> dict[str, Any]:
    """Return what *file* says. Raise when a drawing lacks a key that the page needs."""
    given = tomllib.loads(file.read_text(encoding="utf-8"))
    for number, each in enumerate(given["drawing"], 1):
        needs = ["names"]
        needs += [] if "page" in each else ["title", "text"]
        needs += ["device"] if "rows" in each else []
        if missing := [f"{key}=" for key in needs if key not in each]:
            called = ", ".join(each.get("names", ())) or f"number {number}"
            why = " A drawing with no page= is a group with a title= and a text=."
            raise Mistake(
                f"symbols.toml: the [[drawing]] of {called} has no {' and no '.join(missing)}."
                + (why if "title=" in missing or "text=" in missing else "")
            )
    return given


def find(pages: Iterable[PageData], given: Mapping[str, Any]) -> Found:
    """Return what the drawings of *pages* show, and those of *given*, the content of `symbols.toml`."""
    found = Found()
    for entry in (each for page in pages for each in page.entries if each.rows):
        found.add(entry)
    for each in given["drawing"]:
        if "rows" in each:
            found.add(Entry(each["device"], **{key: each[key] for key in CODE if key in each}))
    return found


def defaults() -> dict[str, str]:
    """Return the symbol of a part with no `symbol=`, by the kind of the part, such as "path" for a `Through`."""
    found = {}
    for name in parts.__all__:
        kind = getattr(parts, name)
        # `Resistance` has the role "Through", and so does `Contact`. Only `Contact` has a symbol
        # of its own.
        if kind is parts.Contact or getattr(kind, "role", None) == name:
            given = inspect.signature(kind).parameters.get("symbol")
            stated = given.default if given else None
            found[name] = stated or getattr(kind, "default_symbol", None)
    return {kind: name for kind, name in found.items() if name}


def sections(
    pages: Sequence[PageData], given: Mapping[str, Any], found: Found, names: Iterable[str] = NAMES
) -> list[Section]:
    """Return the groups of the page, with each of *names* once. Raise when one has no place."""
    entries = [entry for page in pages for entry in page.entries]
    home = {entry.name: page.slug for page in pages for entry in page.entries}
    site = Site({}, home)
    drawings = [(each, list(each["names"])) for each in given["drawing"]]
    words = {name: text for each, _ in drawings for name, text in each["names"].items()}
    notes = words | given["notes"]
    if wrong := sorted(notes.keys() - set(names)):
        raise Mistake(f"symbols.toml has {', '.join(wrong)}, and ferrule has no such symbol")
    kinds = {name: kind for kind, name in defaults().items() if ANSI[name] is ANSI["box"]}

    def types(name: str) -> list[str]:
        """Return the types that draw *name*, in order, without a maker's part whose generic type does."""
        drawn = found.types.get(name, ())
        return [each.name for each in entries if each.name in drawn and each.like not in drawn]

    def group(name: str) -> str:
        """Return the page that has the most types that draw *name*, or "boxes"."""
        slugs = [home[each] for each in types(name)]
        if not slugs:
            raise Mistake(
                f"{name}: no drawing of devices.toml has this symbol, and symbols.toml doesn't "
                "have it. Add a [[drawing]] to symbols.toml with its name in names=. Give it "
                "page=, or title= and text=, and draw the symbol with device=, declare= and rows="
            )
        box = symbols.symbol(name).names in ("inside", "card")
        return "boxes" if box else max(slugs, key=slugs.count)

    def named(name: str) -> Name:
        """Return *name* with what stands under it."""
        if name in kinds:
            kind = f"[`{kinds[name]}`](../reference/api/parts.md#ferrule.parts.{kinds[name]})"
            return Name(name, [kind], [])
        words = [notes[name]] if name in notes else []
        return Name(name, [site.link(each, SLUG) for each in types(name)], words)

    def cards(listed: Iterable[str]) -> list[Card]:
        """Return a card for each pair of drawings of the names *listed*."""
        alike: dict[tuple[int, ...], list[str]] = defaultdict(list)
        for name in listed:
            alike[tuple(id(table[name]) for table in SYMBOLS.values())].append(name)
        return [
            Card([*map(named, same)], {style: draw(found, same[0], style) for style in STYLES})
            for same in alike.values()
        ]

    places = [entry.name for entry in entries]
    groups: dict[str, list[str]] = defaultdict(list)
    rest = {name: group(name) for name in set(names) - words.keys() - kinds.keys()}
    for name in sorted(rest, key=lambda name: (name != "box", places.index(types(name)[0]), name)):
        groups[rest[name]].append(name)
    for each, listed in drawings:
        if "page" in each:
            groups[each["page"]] += listed
    made = [
        Section(f"[{page.title}]({page.slug}.md)", "", cards(groups[page.slug]))
        for page in pages
        if page.slug in groups
    ]
    made += [
        Section(each["title"], each["text"], cards(listed))
        for each, listed in drawings
        if "page" not in each
    ]
    made.append(Section(**given["boxes"], cards=cards(groups["boxes"])))
    made.append(Section(**given["defaults"], cards=cards(kinds)))
    placed = Counter(each.name for section in made for card in section.cards for each in card.names)
    if wrong := sorted(name for name in names if placed[name] != 1):
        raise Mistake(
            f"{', '.join(wrong)}: symbols.toml must put a symbol on the page once. Look for a "
            "second [[drawing]] with its name, or for a page= that is no page of devices.toml"
        )
    return made


def draw(found: Found, name: str, style: str) -> tuple[Picture, ...]:
    """Return symbol *name* in *style*, and then its normally closed side if it has one.

    A symbol that repeats on each line is drawn on one. The earth stub shows that a symbol has a
    ground pin.
    """
    if name not in found.glyphs:
        raise Mistake(
            f"{name}: no row draws this symbol. Add a [[drawing]] to symbols.toml with one"
        )
    look, glyph = PRESETS[style], found.glyphs[name]
    entry = SYMBOLS[look.symbol_set][name]
    if entry.per_line:
        glyph = replace(glyph, lines=1, pins=glyph.pins[:1])
    pictures = []
    # Each side of a selector switch has a name of its own.
    for nc in (False, True) if entry.nc and not name.startswith("selector") else (False,):
        drawn = symbol(replace(glyph, nc=nc), look)
        shapes = [*drawn.shapes]
        if drawn.earth and (pin := drawn.pin("earth", 0)):
            shapes += [drawn.earth.lead, *symbols.stub_mark(pin, look)]
        pictures.append(Picture(cropped(Group(("part",), tuple(shapes)), look), style, "", SCALE))
    return tuple(pictures)


def page(text: str, made: Iterable[Section]) -> tuple[str, dict[str, Picture]]:
    """Return the page with *text* and the groups *made*, and its pictures by the names of their files."""
    lines, files = ["---", "hide:", "  - toc", "---", "", text.strip(), ""], {}
    for section in made:
        lines += [f"## {section.title}", ""]
        lines += [section.text.strip(), ""] if section.text else []
        lines += ['<div class="symbols" markdown>', ""]
        for card in section.cards:
            lines += ["<div markdown>", "", '<div class="names" markdown>', ""]
            for each in card.names:
                lines += _name(each)
            lines += ["</div>", ""]
            names = [each.name for each in card.names]
            for style, pictures in card.pictures.items():
                images = []
                for side, picture in zip(("", "nc"), pictures, strict=False):
                    file = f"{'-'.join(filter(None, (SLUG, names[0], side, style)))}.svg"
                    files[file] = picture
                    what = ", ".join(filter(None, (*names, side, style)))
                    images.append(f'![{what}](images/{file}){{ width="{picture.width}" }}')
                lines += [f'<div class="{style}" markdown="span">{"".join(images)}</div>', ""]
            lines += ["</div>", ""]
        lines += ["</div>", ""]
    return "\n".join(lines), files


def _name(each: Name) -> list[str]:
    """Return the lines of *each* on the page. Many links open with a click."""
    links = ", ".join(each.links)
    few = [links] if links and len(each.links) <= FEW else []
    lines = ["<br>".join([f"`{each.name}`{{ #{each.name} }}", *few, *each.words]), ""]
    if links and not few:
        head = f"<summary>{len(each.links)} device types</summary>"
        lines += [f'<details markdown="span">{head}{links}</details>', ""]
    return lines


def generate(output: Path) -> Path:
    """Write the page and its pictures under *output*, and return the path of the page."""
    pages, given = gen_devices.read(), read()
    text, files = page(given["index"], sections(pages, given, find(pages, given)))
    folder = output / "devices"
    (folder / "images").mkdir(parents=True, exist_ok=True)
    for name, picture in files.items():
        (folder / "images" / name).write_text(picture.text, encoding="utf-8")
    path = folder / f"{SLUG}.md"
    path.write_text(text, encoding="utf-8")
    return path


def main() -> int:
    """Write the page, or stop and say which symbol is missing."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--output-dir", type=Path, required=True, help="The folder of the site")
    generate(parser.parse_args().output_dir.resolve())
    print(f"Wrote the page of the {len(NAMES)} symbols.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
