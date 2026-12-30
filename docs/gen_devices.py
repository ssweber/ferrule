"""Write the device pages of the docs site: how to declare each device, what a row writes, and its symbols.

`docs/devices.toml` holds the words of the pages and a small drawing for each device type. This
script builds each drawing with ferrule and takes everything else from the build: the pins, the
names of the parts and the symbols in `us` and in `iec`. It stops when a drawing has a warning,
when a device type has no entry, and when a part or an option of a type has no line. The entry of a
maker's part can leave out the lines that the entry of its generic type has.

An entry of `devices.toml` has these keys:

- `text` says what the device is, in one sentence or two.
- `declare` is the declaration that the page shows.
- `rows` holds the rows of the drawing, and `setup` declares the other devices in them. `rest` holds
  what must follow the declaration, such as the pins of a PLC that the page says nothing about. The
  page shows none of the three. Each block of `rows` gets a sheet of its own. An entry for a base
  class has no rows, and then no drawing.
- `outside` is true when `setup` and `declare` must stand outside the block of a location, as those
  of a cable must.
- `parts` has a line for each part: the code as `rows` writes it, and what the part is. A line can
  be a table with `text` and `also`, the names of other parts that work the same.
- `options` has a line for each option. One line can explain several, such as "va watts ma".
- `note` is a paragraph after the options.
- `like` names the generic type of a maker's part. Such an entry needs a line only for an option that
  the generic type doesn't have.
- `told` lists the parts that `text` or `note` explains and that no line does.
- `covers` lists the other names that the entry explains, such as the connectors, or the other
  lengths of a cable.
- `show` names the strip that the page shows as a table.
"""

from __future__ import annotations

import argparse
import ast
import inspect
import re
import shutil
import tomllib
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from textwrap import fill, indent
from types import ModuleType
from typing import Any

import ferrule
from ferrule import figures, symbols
from ferrule.built import (
    BuiltEnd,
    BuiltPart,
    BuiltPartRef,
    BuiltPower,
    BuiltProject,
    BuiltRef,
    BuiltRow,
    BuiltWindow,
    part_refs,
)
from ferrule.device import Device
from ferrule.drawing import move
from ferrule.grid.cells import Glyph, cells_of, lead_sides
from ferrule.grid.layers import AtCell
from ferrule.grid.page import Package, Page, package
from ferrule.grid.placed import Placed
from ferrule.hardware import automationdirect, generic
from ferrule.project import DeviceRec
from ferrule.scene import Group, Item, Line, Scene, Shape
from ferrule.style import PRESETS, Style
from ferrule.svg import svg

DATA = Path(__file__).with_name("devices.toml")
STYLES = ("us", "iec")
WORDS = ("Strip", "Terminals", "Bank", "Comb", "Cable")
"""What `from ferrule import *` gives for terminals and cables. They are in no module of `ferrule.hardware`."""
COMMON = {"tag", "description", "leads", "tolerance"}
"""What every device takes. The index page explains these once."""
LEAD = 14.0
"""How far a line runs from a symbol, in points. On a page it runs as far as the texts need."""
MARGIN = 4.0
"""The white space around a picture, in points."""
SCALE = 1.9
"""The pixels on the site for one point of a drawing."""
WIDTH = 88
"""The longest line of a declaration. A code block of the site cuts off what is longer."""
TAB = "    "
COLUMN = 240
"""The widest picture for a column of a table, in pixels. A wider one stands under the table."""

RAILS = {
    ("L", "N"): 'L, N = Rail.supply("L", neutral="N", volts="120vac")',
    ("L1", "L2", "L3"): 'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")',
    ("DC_24V", "DC_0V"): 'DC_24V, DC_0V = Rail.supply("24V", neutral="0V", volts="24vdc")',
    ("PE",): 'PE = Rail.earth("PE")',
}
"""The rails that an entry can use with no declaration of its own, by their names."""


class Mistake(Exception):
    """An entry of `devices.toml` does not fit ferrule."""


@dataclass(frozen=True)
class Row:
    """A line of the table of a device: the code that a row writes, and what it names.

    `also` lists the parts that work as this one does, such as "out2" beside "out1".
    """

    code: str
    text: str
    also: tuple[str, ...] = ()


@dataclass(frozen=True)
class Entry:
    """What `devices.toml` says about one device type. The docstring of the module explains each key."""

    name: str
    text: str = ""
    declare: str = ""
    rows: str = ""
    setup: str = ""
    rest: str = ""
    outside: bool = False
    note: str = ""
    like: str = ""
    parts: tuple[Row, ...] = ()
    options: Mapping[str, str] = field(default_factory=dict)
    told: tuple[str, ...] = ()
    covers: tuple[str, ...] = ()
    show: str = ""

    @property
    def module(self) -> str:
        """The module that has the type."""
        return self._found.__name__

    @property
    def cls(self) -> type[Any]:
        """The class that the entry is about."""
        return getattr(self._found, self.name)

    @property
    def _found(self) -> ModuleType:
        for module in (ferrule, generic, automationdirect):
            if self.name in module.__all__:
                return module
        raise Mistake(f"{self.name}: ferrule has no such name")

    @property
    def source(self) -> str:
        """The drawing file of the entry, with a sheet for each block of its rows."""
        used = _names("\n".join((self.setup, self.declare, self.rest, self.rows)))
        rails = [line for names, line in RAILS.items() if used & set(names)]
        lines = self.rows.strip().splitlines()
        blocks = [
            "\n".join(lines[block.lineno - 1 : block.end_lineno])
            for block in ast.parse("\n".join(lines)).body
        ]
        parts = [
            "from ferrule import *",
            "from ferrule.hardware.automationdirect import *",
            "from ferrule.hardware.generic import *",
            f'Project("{self.name}")',
            'with Location("Panel") as panel:',
            indent("\n".join(rails or ["pass"]), "    "),
        ]
        devices = "\n".join((self.setup.strip(), self.declare.strip(), self.rest.strip()))
        parts.append(devices if self.outside else indent(devices, "    "))
        for number, block in enumerate(blocks, 1):
            parts += [f'with Sheet("{number}"):', indent(block, "    ")]
        if self.show:
            parts.append(f'with Sheet("{len(blocks) + 1}", show=[{self.show}]): ...')
        return "\n".join((*parts, ""))


@dataclass(frozen=True)
class PageData:
    """One page of the site, with the entries of its devices."""

    slug: str
    title: str
    text: str
    entries: tuple[Entry, ...]


@dataclass(frozen=True)
class Picture:
    """A symbol taken out of a page: a scene that is as large as its ink.

    `style` is "us" or "iec". `device` is the tag of the device that the symbol belongs to. `scale`
    is the pixels on the site for one point of the drawing.
    """

    scene: Scene
    style: str
    device: str
    scale: float = SCALE

    @property
    def width(self) -> int:
        """The width on the site, in pixels."""
        return round(self.scene.width * self.scale)

    @property
    def text(self) -> str:
        """The SVG file."""
        return svg(self.scene, PRESETS[self.style])


@dataclass(frozen=True)
class Shown:
    """A line of a table, with what the build gives for it.

    `names` says how a row names the other parts that work the same. `pictures` holds one picture
    for each style.
    """

    row: Row
    pins: str
    names: str
    pictures: tuple[Picture, ...]


@dataclass(frozen=True)
class Drawn:
    """An entry with what its drawing gives.

    `whole` is the box of a device that ferrule draws as a box, or the table of the strip that the
    entry shows. `pins` lists the pins of the device. `faces` has each socket and each plug of a
    device of the drawing, as the generic type of the device, the kind of the face, and True for a
    plug. `parts` has each part that a row can name, by its family, with True for the normally closed
    side. `explained` has those that the entry explains.
    """

    entry: Entry
    rows: tuple[Shown, ...]
    whole: Picture | None = None
    pins: tuple[str, ...] = ()
    faces: frozenset[tuple[str, str, bool]] = frozenset()
    parts: frozenset[tuple[str, bool]] = frozenset()
    explained: frozenset[tuple[str, bool]] = frozenset()


def read(file: Path = DATA) -> tuple[PageData, ...]:
    """Return the pages that *file* describes."""
    found = []
    for page in tomllib.loads(file.read_text(encoding="utf-8"))["page"]:
        entries = []
        for name, given in page["device"].items():
            rows = []
            for code, what in given.pop("parts", {}).items():
                each = {"text": what} if isinstance(what, str) else what
                rows.append(Row(code, each["text"], tuple(each.get("also", ()))))
            told, covers = tuple(given.pop("told", ())), tuple(given.pop("covers", ()))
            entry = Entry(name=name, parts=tuple(rows), told=told, covers=covers, **given)
            if not entry.text and not entry.like:
                raise Mistake(f"{name}: it has no text and no like")
            texts = {"text": given.get("text"), "note": given.get("note"), **entry.options}
            texts |= {row.code: row.text for row in rows}
            if empty := [
                key for key, text in texts.items() if text is not None and not text.strip()
            ]:
                raise Mistake(f"{name}: {', '.join(empty)} has an empty text")
            entries.append(entry)
        found.append(PageData(page["slug"], page["title"], page["text"], tuple(entries)))
    return tuple(found)


def draw(entry: Entry) -> Drawn:
    """Build the drawing of *entry*, check the entry against it, and return its pictures."""
    if not entry.like:
        _check_options(entry)
    if any(len(line) > WIDTH for line in entry.declare.splitlines()):
        raise Mistake(f"{entry.name}: a line of declare is longer than {WIDTH} characters")
    if not entry.rows:
        return Drawn(entry, ())
    source = entry.source
    # No file has this name. The recorder reads the text that it is given.
    project = ferrule.record(Path(f"{entry.name}.py"), source=source)
    built = ferrule.build(project)
    pages = {name: package(built, PRESETS[name]) for name in STYLES}
    for found in [*built.findings, *(f for each in pages.values() for f in each.findings)]:
        if found.level != "info":
            raise Mistake(f"{entry.name}: its drawing has a finding.\n{found}\n{source}")
    types = types_of(entry)
    recs = [rec for rec in project.devices if rec.type in types]
    own = _own(entry, recs, built)
    shown, covered = [], _named_in(entry)
    for row in entry.parts:
        number, refs = _refs(entry, built, row, own)
        ref = refs[0]
        if ref.part is not None:
            covered |= {(name, _side(ref)) for name in (_family(ref.part), *row.also)}
        sheet = {name: [p for p in pages[name].pages if p.number == number] for name in STYLES}
        pictures = tuple(
            Picture(_symbol(entry, row, sheet[name], refs, PRESETS[name]), name, ref.device)
            for name in STYLES
        )
        pins = ", ".join(filter(None, map(_pins, refs)))
        shown.append(Shown(row, pins, _siblings(built, own, ref, row), pictures))
    parts = {(_family(part.name), nc) for part in _parts(built, own) for nc in _sides(part)}
    if not entry.like:
        _check_parts(entry, parts, covered)
    faces = [(rec, face) for rec in project.devices for face in rec.attach.values()]
    return Drawn(
        entry,
        tuple(shown),
        None if entry.like else _whole(entry, pages, own),
        # A module can hold several of the type, and one of them says it all.
        tuple(dict.fromkeys(recs[0].number(pin) for pin in recs[0].pins.values())) if recs else (),
        # A part of one maker has faces of its own, which a page of a generic type says nothing about.
        frozenset(
            (rec.generic, face.kind, face.plug)
            for rec, face in faces
            if rec.type not in automationdirect.__all__
        ),
        frozenset(parts),
        frozenset(covered | {(name, False) for name in entry.told}),
    )


def _names(code: str) -> set[str]:
    """Return each name that *code* uses and does not bind."""
    names = [node for node in ast.walk(ast.parse(code)) if isinstance(node, ast.Name)]
    bound = {name.id for name in names if isinstance(name.ctx, ast.Store)}
    return {name.id for name in names} - bound


def types_of(entry: Entry) -> set[str]:
    """Return the type of *entry*, or the types of its declaration that are made from a base class."""
    tree = ast.parse(entry.declare)
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
    made = {node.name for node in classes if entry.name in map(ast.unparse, node.bases)}
    if made or entry.name in _names(entry.declare):
        return {entry.name} | made
    shipped = vars(generic) | vars(automationdirect)
    found = {name: shipped.get(name) for name in _names(entry.declare)}
    return {n for n, cls in found.items() if isinstance(cls, type) and issubclass(cls, entry.cls)}


Own = Mapping[str, set[str] | None]
"""The names that rows use for the parts of the devices of an entry, by the tag that they write.

It holds None for a strip, a cable or a pre-made cable, whose rows name anything on that tag.
"""


def _own(entry: Entry, recs: Iterable[DeviceRec], built: BuiltProject) -> Own:
    """Return the names of the parts of *recs*, or of the strips or the cables of *entry*.

    No row names a mechanical interlock, so its entry shows the devices that it is mounted on.
    """
    if issubclass(entry.cls, ferrule.Cable):
        return dict.fromkeys(cable.tag for cable in built.cables)
    if not issubclass(entry.cls, Device):
        return dict.fromkeys(strip.tag for strip in built.strips)
    if entry.cls.mech_interlock:
        return dict.fromkeys(tag for held in built.interlocks for tag in held.hosts)
    own: dict[str, set[str] | None] = {}
    for rec in recs:
        if rec.premade:
            own[rec.tag] = None
        elif rec.named_on is not None:
            # A row names the contact of a block on the device that holds the block.
            names = own.setdefault(rec.named_on.tag, set())
            assert names is not None
            names |= set(rec.named_as.values())
        else:
            own[rec.tag] = set(rec.names or rec.parts)
    if not own:
        raise Mistake(f"{entry.name}: its drawing has no device of this type")
    return own


def _named_in(entry: Entry) -> set[tuple[str, bool]]:
    """Return the parts that the declaration of *entry* names, such as `power_supply.pos("24vdc")`.

    The page shows the declaration, so these parts need no line in the table.
    """
    tree = ast.parse(entry.declare)
    return {(node.attr, False) for node in ast.walk(tree) if isinstance(node, ast.Attribute)}


# ── The rows ────────────────────────────────────────────────────────────


Place = BuiltRef | BuiltWindow
"""A part, a terminal, a core or the opening of a sensor, as a row of the build names it."""


def _refs(entry: Entry, built: BuiltProject, row: Row, own: Own) -> tuple[int, list[Place]]:
    """Return what the code of *row* names on the devices *own*, and the number of its sheet.

    A row names one part of a device, or several terminals of a strip.
    """
    call = ast.unparse(ast.parse(row.code, mode="eval"))
    verb = call.partition("(")[0]
    lines = {
        node.lineno
        for node in ast.walk(ast.parse(entry.source))
        if isinstance(node, ast.Call) and ast.unparse(node) == call
    }
    for sheet in built.sheets:
        refs: list[Place] = [
            ref
            for kind, line, items in _written(sheet.blocks)
            if kind == verb and line in lines
            for item in items
            for ref in ([item] if isinstance(item, BuiltWindow) else part_refs(item))
            if ref.device in own and _names_part(own[ref.device], ref.part)
        ]
        if refs:
            return sheet.number, refs
    raise Mistake(f"{entry.name}: no row of its drawing names it with {row.code}")


def _names_part(names: set[str] | None, part: str | None) -> bool:
    """Say whether *part* is one of *names*. A screw is no part, and None holds every name."""
    return names is None or part is None or part in names


def _written(
    blocks: Iterable[BuiltPower | BuiltRow | BuiltEnd],
) -> Iterator[tuple[str, int, tuple[Any, ...]]]:
    """Return the verb, the line and the items of each block, row and end in *blocks*."""
    for block in blocks:
        match block:
            case BuiltEnd():
                yield block.kind, block.line, (block.item,)
            case BuiltPower():
                yield "power", block.line, block.sources
                yield from _written(block.body)
            case BuiltRow():
                yield "wire", block.line, block.items
                yield from _written(block.body)


def _pins(ref: Place) -> str:
    """Return the pins of *ref* line by line, such as `1L1-2T1, 3L2-4T2`."""
    if isinstance(ref, BuiltWindow):
        return ""
    lines = []
    for line in ref.pins:
        names = [str(at.pin).partition(":")[2] for at in line]
        # A hyphen between "+" and "-" would read as a sign.
        lines.append(("-" if all(name.isalnum() for name in names) else " to ").join(names))
    return ", ".join(lines)


def _family(name: str) -> str:
    """Return the family of part *name*: "aux" for "aux[2]"."""
    return name.partition("[")[0]


def _parts(built: BuiltProject, own: Own) -> list[BuiltPart]:
    """Return the parts of *own* that a row can name."""
    return [
        part
        for device in built.devices
        if (names := own.get(device.tag)) is not None
        for part in device.parts
        if part.role != "Reference" and part.name in names
    ]


def _sides(part: BuiltPart) -> set[bool]:
    """Return the sides of *part* that a row can name. True is the normally closed one."""
    return {nc for nc, poles in ((False, part.poles), (True, part.nc)) if poles} or {False}


def _side(ref: Place) -> bool:
    """Say whether *ref* names the normally closed side of a contact."""
    return isinstance(ref, BuiltPartRef) and ref.nc


def _siblings(built: BuiltProject, own: Own, ref: Place, row: Row) -> str:
    """Return how a row names the other parts that work as *ref* does, or nothing when there is none."""
    if ref.part is None:
        return ""
    family = _family(ref.part)
    code = row.code.partition("(")[2].removesuffix(")")
    if row.also:
        others = [code.replace(f".{family}", f".{other}", 1) for other in row.also]
        return _listed([f"`{other}`" for other in others], "and")
    if ref.part == family or ref.part not in code:
        return ""
    others = [
        code.replace(ref.part, part.name)
        for part in _parts(built, {ref.device: own[ref.device]})
        if _family(part.name) == family and _side(ref) in _sides(part) and part.name != ref.part
    ]
    if len(others) < 3:
        return _listed([f"`{other}`" for other in others], "and") if others else ""
    return f"`{others[0]}` to `{others[-1]}`"


def _check_parts(
    entry: Entry, parts: set[tuple[str, bool]], covered: Iterable[tuple[str, bool]]
) -> None:
    """Raise when one of *parts* is not in *covered* and *entry* doesn't tell of it."""
    told = {(name, False) for name in entry.told}
    if left := sorted(name + (".nc" if nc else "") for name, nc in parts - {*covered} - told):
        raise Mistake(f"{entry.name}: no line explains its parts {', '.join(left)}")
    if left := sorted(name for name, _ in told & {*covered} | told - parts):
        raise Mistake(f"{entry.name}: told has {', '.join(left)}, which has a line or is no part")


def check_likes(drawn: Mapping[str, Drawn]) -> None:
    """Raise when a maker's part has a part or an option that neither its entry nor that of its generic type explains."""
    for each in drawn.values():
        if not (entry := each.entry).like:
            continue
        generic_type = drawn[entry.like]
        for name in (entry.name, *entry.covers):
            code = re.sub(rf"\b{entry.name}\b", name, entry.declare)
            one = replace(entry, name=name, declare=code)
            _check_options(one, options(generic_type.entry.cls))
            _check_parts(one, {*draw(one).parts}, generic_type.explained)


def options(cls: type[Any]) -> set[str]:
    """Return the keywords of a declaration of *cls*, without those that every device takes."""
    if issubclass(cls, ferrule.Terminals | ferrule.Bank | ferrule.Comb):
        return {each.name for each in fields(cls)} - {"size"}
    if not issubclass(cls, Device):
        given = inspect.signature(cls).parameters.values()
        return {each.name for each in given if each.kind is each.KEYWORD_ONLY} - COMMON
    base = {each.name for each in fields(Device)}
    return ({each.name for each in fields(cls)} - base | set(cls.takes)) - COMMON


def _check_options(entry: Entry, known: Iterable[str] = ()) -> None:
    """Raise when the option lines of *entry* and the options of its class differ, without those in *known*."""
    has = options(entry.cls) - {*known}
    lines = {name for key in entry.options for name in key.split()}
    if left := sorted(has - lines):
        raise Mistake(f"{entry.name}: no line explains its options {', '.join(left)}")
    if left := sorted(lines - has):
        raise Mistake(f"{entry.name}: a line explains {', '.join(left)}, which it does not take")


# ── The pictures ────────────────────────────────────────────────────────


def _symbol(
    entry: Entry, row: Row, pages: Sequence[Page], refs: Sequence[Place], style: Style
) -> Scene:
    """Return the symbols that *pages* draw for *refs*, the places that *row* names."""
    found = [_drawn(entry, row, pages, ref) for ref in refs]
    if len({id(placed) for placed, _ in found}) != 1:
        raise Mistake(f"{entry.name}: two pages draw {row.code}, not one")
    placed, indexes = found[0][0], [index for _, index in found]
    # The mark of a mechanical interlock stands between two symbols, so the picture has both.
    indexes += [other for index in indexes for other in placed.grid.glyphs[index].interlocked]
    return cut_out(placed, list(dict.fromkeys(indexes)), style)


def _drawn(entry: Entry, row: Row, pages: Sequence[Page], ref: Place) -> tuple[Placed, int]:
    """Return the page that draws the symbol of *ref*, and the index of the symbol."""
    found: dict[tuple[bool, int, bool], list[tuple[Placed, int]]] = {}
    for page in pages:
        for index, glyph in enumerate(page.placed.grid.glyphs):
            if shared := _shared(page.placed, glyph, ref):
                same = ref.part is not None and ref.part in (glyph.part, *glyph.parts)
                # A derived symbol is a terminal that a wire of the row passes. It counts only when
                # the row starts at that terminal and so has no other symbol for it.
                rank = (same, shared, glyph.kind != "derived")
                found.setdefault(rank, []).append((page.placed, index))
    # The two sides of a changeover contact share a pin, so the symbol with the most pins counts.
    best = found[max(found)] if found else []
    if len(best) != 1:
        raise Mistake(f"{entry.name}: {len(best)} symbols draw {row.code}, not one")
    return best[0]


def _shared(placed: Placed, glyph: Glyph, ref: Place) -> int:
    """Return how many pins of *ref* the symbol of *glyph* draws. The opening of a sensor counts as one."""
    if glyph.device != ref.device:
        return 0
    if isinstance(ref, BuiltWindow):
        return int(glyph.kind == "window")
    if glyph.kind in ("pin", "window"):
        return 0
    cells = [placed.grid.cells[at] for at in cells_of(glyph)]
    ports = {port.pin for cell in cells for port in cell.ports if port.pin is not None}
    return len(ports & {at.pin for line in ref.pins for at in line})


def cut_out(placed: Placed, indexes: Sequence[int], style: Style) -> Scene:
    """Return the symbols of the glyphs *indexes*, with their own texts and a short line at each pin.

    A wire number, a reference and a comment belong to the page, so the picture has none of them.
    """
    shapes: list[Shape] = []
    for index in indexes:
        glyph, sym = placed.grid.glyphs[index], placed.glyphs[index]
        shapes += sym.shapes
        for at in cells_of(glyph):
            cell = placed.grid.cells[at]
            for side in lead_sides(glyph, cell):
                pin = sym.pin("out" if side == "E" else "in", cell.line or 0)
                if pin is not None and side in "WE":
                    dx, dy = placed.flow.xy(LEAD if side == "E" else -LEAD, 0.0)
                    shapes.append(Line(pin.x, pin.y, pin.x + dx, pin.y + dy, "line"))
    glyphs = [placed.grid.glyphs[index] for index in indexes]
    marked = {AtCell(*cells_of(glyph)[-1]) for glyph in glyphs if glyph.interlocked}
    for put in placed.puts:
        entry = placed.entries[put.entry]
        own = entry.layer in ("labels", "pins", "stubs")
        if (own and getattr(entry.at, "glyph", None) in indexes) or (
            entry.layer == "links" and entry.at in marked
        ):
            shapes += [*put.shapes, *put.texts]
    tag = placed.grid.glyphs[indexes[0]].device or ""
    return cropped(Group(("part",), tuple(shapes), (("device", tag),)), style)


def _whole(entry: Entry, pages: Mapping[str, Package], own: Own) -> Picture | None:
    """Return the box of a device in *own*, or the table of the strip that *entry* shows, if any."""
    first = STYLES[0]
    if entry.show:
        tables = [table for page in pages[first].pages for table in page.tables]
        return Picture(cropped(tables[0], PRESETS[first]), first, dict(tables[0].data)["strip"])
    boxes = [
        Picture(_box(figure, PRESETS[name]), name, figure.device)
        for name in STYLES
        for page in pages[name].pages
        for figure in page.figures
        if figure.device in own
    ]
    # The page shows one picture and says that it is the same in both looks.
    if len({(box.device, box.text) for box in boxes}) != len({box.device for box in boxes}):
        raise Mistake(f"{entry.name}: its box differs between {' and '.join(STYLES)}")
    return boxes[0] if boxes else None


def _box(figure: figures.FigurePlace, style: Style) -> Scene:
    """Return the whole box of a device, without the references to the rows of its terminals."""
    terminals = tuple(replace(each, zone=None) for each in figure.terminals)
    return cropped(figures.draw(replace(figure, terminals=terminals), style), style)


def cropped(group: Group, style: Style) -> Scene:
    """Return a scene that holds *group* and is as large as its ink, with the margin."""
    ink = symbols.ink(list(shapes_of(group)), style)
    moved = _moved(group, MARGIN - ink.x, MARGIN - ink.y)
    return Scene(ink.w + 2 * MARGIN, ink.h + 2 * MARGIN, (moved,), fit_dashes=True)


def shapes_of(item: Item) -> Iterator[Shape]:
    """Return *item*, or each shape in it when it is a group."""
    if isinstance(item, Group):
        for each in item.items:
            yield from shapes_of(each)
    else:
        yield item


def _moved(item: Item, dx: float, dy: float) -> Item:
    if isinstance(item, Group):
        return Group(item.classes, tuple(_moved(each, dx, dy) for each in item.items), item.data)
    return move(item, dx, dy)


# ── The pages ───────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Site:
    """Every entry with its drawing, by name. `home` maps each name to the page that explains it."""

    drawn: Mapping[str, Drawn]
    home: Mapping[str, str]

    def link(self, name: str, slug: str) -> str:
        """Return a link from page *slug* to the entry of *name*."""
        page = "" if self.home[name] == slug else f"{self.home[name]}.md"
        return f"[`{name}`]({page}#{name.lower()})"

    def fitting(self, name: str) -> list[str]:
        """Return the types with a plug for a socket of *name*, or with a socket for its plug."""
        faces = set().union(*(each.faces for each in self.drawn.values()))
        wanted = {(kind, not plug) for owner, kind, plug in faces if owner == name}
        fit = {owner for owner, kind, plug in faces if (kind, plug) in wanted}
        return [each for each in self.drawn if each in fit]


def _page(page: PageData, site: Site) -> str:
    """Return the text of *page*."""
    lines = [f"# {page.title}", "", page.text.strip(), ""]
    lines += ["The examples on this page need these imports:", "", "```python"]
    lines += ["from ferrule import *", *_imports(page.entries), "```", ""]
    for entry in page.entries:
        lines += _entry(site.drawn[entry.name], page.slug, site)
    return "\n".join(lines)


def _imports(entries: Iterable[Entry]) -> list[str]:
    """Return the import of each type that *entries* are about or that their declarations use."""
    names = {name for entry in entries for name in (entry.name, *_names(entry.declare))}
    lines = []
    for module in (automationdirect, generic):
        if found := sorted(names & {*module.__all__}, key=str.lower):
            line = f"from {module.__name__} import {', '.join(found)}"
            if len(line) > WIDTH:
                listed = fill(", ".join(found), WIDTH, initial_indent=TAB, subsequent_indent=TAB)
                line = f"from {module.__name__} import (\n{listed},\n)"
            lines.append(line)
    return lines


def _entry(drawn: Drawn, slug: str, site: Site) -> list[str]:
    """Return the lines of one entry."""
    entry = drawn.entry
    lines = [f"## {entry.name}", ""]
    if entry.like:
        lines += [_facts(entry), ""]
    if entry.text:
        lines += [entry.text.strip(), ""]
    if entry.declare:
        lines += ["```python", entry.declare.strip(), "```", ""]
    if entry.like:
        pins = f"Its pins are {_listed(_runs(drawn.pins), 'and')}. " if drawn.pins else ""
        lines += [f"{pins}{site.link(entry.like, slug)} shows how to use it.", ""]
    # A picture that is much wider than its column would be too small to read there.
    lines_of = list(enumerate(drawn.rows, 1))
    wide = [each for each in lines_of if any(p.width > COLUMN for p in each[1].pictures)]
    if narrow := [each for each in lines_of if each not in wide]:
        lines += [
            '<div class="device" markdown>',
            "",
            "| In a row | `us` | `iec` |",
            "|---|---|---|",
        ]
        for number, shown in narrow:
            first = [f"`{shown.row.code}`", shown.row.text]
            first += [f"Also {shown.names}"] if shown.names else []
            first += [f"<small>{shown.pins}</small>"] if shown.pins else []
            images = [_image(entry, p, p.style, str(number), p.style) for p in shown.pictures]
            lines.append(f"| {'<br>'.join(first)} | {' | '.join(images)} |")
        lines += ["", "</div>", ""]
    for number, shown in wide:
        looks = _listed([f"`{p.style}`" for p in shown.pictures], "and in")
        lines += [f"`{shown.row.code}`: {shown.row.text}, in {looks}.", ""]
        for p in shown.pictures:
            lines += [_linked(_image(entry, p, p.style, str(number), p.style)), ""]
    if drawn.whole:
        lines += [
            "The strip as a table, in a sample drawing."
            if entry.show
            else "The box with every terminal, wired in a sample drawing. It is the same in both looks.",
            "",
            _linked(_image(entry, drawn.whole, "the table" if entry.show else "the box", "whole")),
            "",
        ]
    for names, text in entry.options.items():
        lines.append(f"- {', '.join(f'`{name}=`' for name in names.split())}: {text}.")
    if not entry.like:
        lines += _mounting(entry.name, slug, site)
    if lines[-1]:
        lines.append("")
    if entry.note:
        lines += [entry.note.strip(), ""]
    return lines


def _facts(entry: Entry) -> str:
    """Return the maker, the part number and the maker's words for the part of *entry*."""
    cls = entry.cls
    return f"{cls.maker} {cls.part}. {cls.catalog.rstrip('.')}."


def _image(entry: Entry, picture: Picture, what: str, *names: str) -> str:
    """Return *picture* in Markdown. *what* says what it shows, and *names* are those of its file."""
    return f'![{entry.name}, {what}](images/{_file(entry, *names)}){{ width="{picture.width}" }}'


def _linked(image: str) -> str:
    """Return *image* with a link to its file, so that a reader on a phone can open it."""
    return f"[{image}]({image.partition('](')[2].partition(')')[0]})"


def _file(entry: Entry, *names: str) -> str:
    """Return the name of a picture of *entry*. *names* are its line of the table and its style, or "whole"."""
    return f"{'-'.join((entry.name.lower(), *names))}.svg"


def _mounting(name: str, slug: str, site: Site) -> list[str]:
    """Return a line with the types that `.mount()` joins with *name*, when there are any."""
    if not (found := site.fitting(name)):
        return []
    return [f"- `.mount(...)`: Joins it with {_listed([site.link(e, slug) for e in found], 'or')}."]


def _runs(names: Sequence[str]) -> list[str]:
    """Return *names* with each run of four or more numbers in order as one text, such as "1 to 8".

    The numbers come in order when every name is one.
    """
    if all(name.isdecimal() for name in names):
        names = sorted(names, key=int)
    runs: list[list[str]] = []
    for name in names:
        number = name[len(name.rstrip("0123456789")) :]
        head = name.removesuffix(number)
        if runs and number and runs[-1][-1] == f"{head}{int(number) - 1}":
            runs[-1].append(name)
        else:
            runs.append([name])
    return [text for run in runs for text in (run if len(run) < 4 else [f"{run[0]} to {run[-1]}"])]


def _listed(names: Sequence[str], word: str) -> str:
    """Return *names* as a list in a sentence, with *word* before the last one."""
    return f" {word} ".join(filter(None, (", ".join(names[:-1]), names[-1])))


def _index(pages: Sequence[PageData], site: Site, text: str) -> str:
    """Return the text of the page that lists every type."""
    lines = [text.strip(), ""]
    for page in pages:
        lines += [f"## [{page.title}]({page.slug}.md)", ""]
        for entry in page.entries:
            what = entry.text.strip()
            if entry.like:
                what = f"{_facts(entry)} {what}".strip()
            else:
                what = what.partition(". ")[0].removesuffix(".") + "."
            lines.append(f"- {site.link(entry.name, 'index')}: {what}")
        lines.append("")
    return "\n".join(lines)


def check_coverage(pages: Iterable[PageData]) -> None:
    """Raise when a type that ferrule ships has no entry, or two."""
    entries = [entry for page in pages for entry in page.entries]
    names = [name for entry in entries for name in (entry.name, *entry.covers)]
    wanted = {*generic.__all__, *automationdirect.__all__, *WORDS}
    if left := sorted(wanted - set(names)):
        raise Mistake(f"devices.toml has no entry for {', '.join(left)}")
    if twice := sorted({name for name in names if names.count(name) > 1}):
        raise Mistake(f"devices.toml has two entries for {', '.join(twice)}")


def generate(output: Path, pages: Sequence[PageData], text: str) -> tuple[Path, ...]:
    """Write *pages*, their pictures and the index page under *output*, and return the paths of the pages."""
    folder = output / "devices"
    if folder.exists():
        shutil.rmtree(folder)
    (folder / "images").mkdir(parents=True)
    drawn = {entry.name: draw(entry) for page in pages for entry in page.entries}
    check_likes(drawn)
    site = Site(drawn, {entry.name: page.slug for page in pages for entry in page.entries})
    for each in drawn.values():
        files = {
            _file(each.entry, str(number), picture.style): picture
            for number, shown in enumerate(each.rows, 1)
            for picture in shown.pictures
        }
        if each.whole:
            files[_file(each.entry, "whole")] = each.whole
        for name, picture in files.items():
            (folder / "images" / name).write_text(picture.text, encoding="utf-8")
    texts = {page.slug: _page(page, site) for page in pages}
    texts["index"] = _index(pages, site, text)
    for slug, content in texts.items():
        (folder / f"{slug}.md").write_text(content.rstrip() + "\n", encoding="utf-8")
    return tuple(folder / f"{slug}.md" for slug in texts)


def main() -> int:
    """Write the pages, or stop and say what is wrong with an entry."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--output-dir", type=Path, required=True, help="The folder of the site")
    args = parser.parse_args()
    pages, text = read(), tomllib.loads(DATA.read_text(encoding="utf-8"))["index"]
    check_coverage(pages)
    paths = generate(args.output_dir.resolve(), pages, text)
    print(f"Wrote {len(paths)} device pages.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
