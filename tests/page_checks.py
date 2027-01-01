"""Check what the references, the figures and the stubs of a package name.

Each check reads the built project and the placed pages of a package. It
reads the place of each part, arrow and terminal from the pages and the
figures. Each returns what is wrong as sentences, so a test can run it on
any drawing. `package_faults()` runs them all.

The checks use some helpers that `_refer()` of `ferrule.grid.page` uses
to write the references. `xref.cite()` turns a place into the text of a
reference, and `figures.spot()` gives the place of a terminal.
`refs.end()` says which arrows are the two ends of a point, and
`xref.Moves` says which part moves which. A mistake in one of these
helpers can pass the checks here. The tests of `ferrule.xref` and of
`ferrule.grid.refs` check those helpers.

- `references_of()` says what each reference names.
  `unnamed_references()` reports a reference that names nothing, and a
  missing reference.
- `box_faults()` checks which page draws the box of each device, that the box is
  whole, and where it stands.
- `figure_faults()` checks the references in the boxes and to them.
- `line_end_faults()` checks that each text at the end of a line cites the
  place that it stands for, and that the place refers back.
- `cut_faults()` checks the reference at each arrow and name of a page cut.
- `idle_rails()` reports a name, an arrow or a symbol that starts a block
  and has no line, and a name of a rail or an `as` name that no line ends at.
- `earth_faults()` checks the name beside each earth mark.
- `silent_faults()` reports a text of a slot that prints nothing.
- `spare_faults()` reports a line that runs into the stub of a spare core
  of a cable.
- `line_faults()` reports two lines of a page that lie on each other, or too
  close for the hop of one of them.
- `chevron_faults()` reports a chevron of a molded plug that stands on
  other ink or on a text.
- `tag_faults()` reports a module terminal of a free pin that prints the
  wrong texts: the first of a run prints the module's tag, and the others
  do not.
- `pitch_faults()` reports free pins that stand closer together than their
  texts allow or further apart than they need, and a cable with more than
  one pitch on its pages.
- `room_faults()` reports an overlap that the page does not report, and the
  name of a pin that leaves its box. `unsaid()` compares
  the drawn texts itself.
- `address_faults()` reports a PLC address that a card prints on another
  line than that of its own pin, or leaves out.
- `weight_faults()` reports a connected line that changes its pen along the
  way.
- `location_faults()` reports a device outside the panel that stands in no
  box of its own location, and a box that holds something else.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from itertools import chain, combinations, pairwise

from oracle import EPS, DrawnPin, Place, drawn_figures

from ferrule import figures, fonts, symbols, xref
from ferrule.built import (
    BuiltCords,
    BuiltEnd,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRow,
    part_refs,
    point_refs,
    row_pins,
    source_pins,
)
from ferrule.frame import Frame
from ferrule.grid import refs
from ferrule.grid.boxed import boxed
from ferrule.grid.cells import CUT_KINDS, NAME_KINDS, Glyph, Grid, cells_of
from ferrule.grid.layers import AtBox, AtLead, AtList, AtPort, AtSlot, Entry, OnGlyph
from ferrule.grid.overlaps import overlaps
from ferrule.grid.page import Package, Page, draw
from ferrule.grid.placed import Placed, wires
from ferrule.grid.refs import PART_KINDS, arrow_ends
from ferrule.grid.sheet import composed
from ferrule.ids import NodeId, PinId, RailId, TerminalId
from ferrule.project import name_order
from ferrule.rows import CLEAR
from ferrule.scene import (
    Arc,
    Box,
    Group,
    Item,
    Line,
    Polyline,
    Rect,
    Shape,
    Text,
    inked,
)
from ferrule.style import STYLE, Style

# What a reference names: the name of each thing that stands at the place of its text.
Named = tuple[str, ...]
# The references of one part on one page: (mark, what the line names) for each line.
Lines = list[tuple[str | None, Named]]
Places = dict[str, list[xref.Spot]]


def named(text: str, among: Iterable[str], places: Places, style: Style = STYLE) -> Named:
    """Return the name of each thing of *among* that has a place which *text* names.

    A text that names no place, such as "(not drawn)", is returned as it is.
    """
    if text in (xref.NOT_DRAWN, xref.SPARE):
        return (text,)
    return tuple(
        sorted(
            name
            for name in among
            if any(xref.cite(spot, style) == text for spot in places.get(name, ()))
        )
    )


def candidates(key: xref.Key, moves: xref.Moves) -> list[str]:
    """Return the name of each part that a reference under part *key* can name."""
    device, _ = key
    if key in moves.moved:
        return [f"{device}.{part}" for part in moves.moved[key]]
    if key in moves.operator:
        return [f"{device}.{moves.operator[key]}"]
    return []


def cites(text: str) -> list[str]:
    """Return each reference of *text*, which holds references with a space between them."""
    return [word if word.endswith(")") else word + ")" for word in text.split(") ") if word]


def references(page: Page) -> dict[int, list[Entry]]:
    """Return the references of *page* that print a text, by the glyph that prints them.

    The references of a coil stand in its contact list. The references at the
    end of a stub are not in the value (`line_ends`).
    """
    found: dict[int, list[Entry]] = {}
    for entry in page.placed.entries:
        if entry.layer != "references" or not entry.text:
            continue
        if isinstance(entry.at, AtList) or (
            isinstance(entry.at, AtSlot) and entry.at.name == "refs"
        ):
            found.setdefault(entry.at.glyph, []).append(entry)
    return found


@dataclass(frozen=True)
class LineEnd:
    """A text or a symbol at the end of a line that stands for the place where the line goes on.

    `glyph` is the index of the glyph, or None for the name at the end of a
    stub. `pins` holds the pins that it gives, and `at` its place. `words`
    holds the references that it prints.
    """

    glyph: int | None
    text: str
    pins: tuple[PinId, ...]
    at: xref.Spot
    words: tuple[str, ...]


def line_ends(page: Page) -> list[LineEnd]:
    """Return each name and each symbol of *page* that a line ends at or starts from, from the top down."""
    put, grid = page.placed, page.placed.grid
    said: dict[tuple[int, str], list[str]] = {}
    for entry in put.entries:
        if entry.layer == "references" and isinstance(entry.at, AtSlot) and entry.text:
            said.setdefault((entry.at.glyph, entry.at.name), []).extend(cites(entry.text))
    found: list[tuple[tuple[int, int], LineEnd]] = []

    def add(index: int, stub: str | None, text: str, names: Iterable[NodeId | None]) -> None:
        glyph, sym = grid.glyphs[index], put.glyphs[index]
        pins = tuple(dict.fromkeys(name for name in names if isinstance(name, PinId)))
        pin = sym.pins[0] if stub is None else next(p for p in sym.pins if p.name == stub)
        row = None if stub is None else put.middle(glyph.track, glyph.column)[1]
        at = xref.Spot(page.label, pin.x, pin.y, row)
        words = tuple(said.get((index, "refs" if stub is None else "rail"), ()))
        end = LineEnd(index if stub is None else None, text, pins, at, words)
        found.append(((glyph.track, glyph.column), end))

    for index, glyph in enumerate(grid.glyphs):
        on = [port for cell in cells_of(glyph) for port in grid.cells[cell].ports]
        if glyph.kind in ("rail", "return", "arrow", "point"):
            names = [*(n for port in on for n in port.names), glyph.output]
            add(index, None, glyph.text, names)
        elif glyph.kind == "source":
            add(index, None, glyph.text, [port.pin for port in on])
    for stub in grid.stubs:
        if stub.name == "return":
            text = f"the stub of {', '.join(str(port.pin) for port in stub.pins)}"
            add(stub.glyph, stub.name, text, stub.to.names)
    return [end for _, end in sorted(found, key=lambda each: each[0])]


def line_end_faults(built: BuiltProject, pages: Package, style: Style = STYLE) -> list[str]:
    """Return each text at the end of a line that does not cite exactly the places where the line goes on.

    A text can stand for one of these places:

    - A pin on a figure, such as "PS1 - / 2" or "R3-A1". The text cites the
      pin's terminal on the figure of its own page, or else on the first figure
      that draws it. The terminal prints a zone. `figure_faults()` checks the
      zone.
    - A pin that a row draws, and only on another page, such as "LS1 14 / 2".
      The text cites one arrow. That is an arrow on the sheet that draws the pin,
      at the point of the pin. A pin on the point of a rail is left out, because
      every page names the rail. An output of a transformer counts there too.
    - The `as` name of a row of another page. The text cites the arrow with
      that name on the sheet of the row.

    An arrow where a line leaves its page cites exactly the texts that cite it,
    and at least one. A text on the page of the arrow cites it only when no text
    on another page does. No text cites anything else. So no text cites its own line.
    One text may cite an arrow though nothing above asks for it: an `as` name that an error put
    on a rail, or that its sheet also gives to another row. The arrow has that name, shares a
    point with the text, stands on another page and refers back.
    A wire to a pin on a figure has one arrow at most.
    A name of a rail alone, such as "N1", stands for no one place.
    """
    figured: dict[PinId, dict[str, str]] = {}
    zones: set[PinId] = set()
    drawn: dict[NodeId, set[int]] = {}
    # The pages that draw each pin, and those with the end of the row of each `as` name.
    pages_of: dict[NodeId, set[str]] = {}
    homes_on: dict[tuple[int, str], set[str]] = {}
    ends: list[tuple[Page, LineEnd]] = []
    # How many arrows of the pages give each pin.
    arrows_to: Counter[PinId] = Counter()
    # The arrows where a line leaves its sheet, by the reference to each.
    arrows: dict[str, list[tuple[Page, LineEnd, set[NodeId | None]]]] = {}
    for page in pages.pages:
        grid = page.placed.grid
        for figure in page.figures:
            for terminal in figure.terminals:
                pin = PinId(figure.device, terminal.pin)
                spot = figures.spot(page.label, terminal)
                figured.setdefault(pin, {})[page.label] = xref.cite(spot, style)
                if terminal.zone is not None and terminal.zone.text:
                    zones.add(pin)
        for glyph in grid.glyphs:
            if glyph.kind in ("part", "end"):
                for pin in ports(grid, glyph):
                    drawn.setdefault(pin, set()).add(page.number)
            # A row can end at a terminal, so a terminal shows where its `as` name is too.
            if glyph.kind in ("part", "end", "terminal"):
                for pin in ports(grid, glyph):
                    pages_of.setdefault(pin, set()).add(page.label)
        for end in line_ends(page):
            glyph = None if end.glyph is None else grid.glyphs[end.glyph]
            cells = [] if glyph is None else [grid.cells[at] for at in cells_of(glyph)]
            if glyph is not None and glyph.kind == "arrow":
                arrows_to.update(end.pins)
            if (
                glyph is not None
                and glyph.kind in ("arrow", "point")
                and any(cell.sides for cell in cells)
                and all({*cell.sides} <= {"W", "N"} for cell in cells)
            ):
                homes_on.setdefault((page.number, end.text), set()).add(page.label)
            if (
                glyph is not None
                and glyph.kind == "arrow"
                and all({*cell.sides} <= {"W", "N"} for cell in cells)
            ):
                points = {cell.w.point for cell in cells if cell.w is not None}
                arrows.setdefault(xref.cite(end.at, style), []).append((page, end, points))
            else:
                ends.append((page, end))
    rails = {point.id for point in built.points if point.rails}
    numbers: dict[NodeId | None, str | None] = {point.id: point.name for point in built.points}
    outputs = source_pins(built)
    points_of = {PinId(d.tag, name): p for d in built.devices for name, p in d.points.items()}
    homes: dict[BuiltPointRef, int] = {}
    # The pins at the end of the row of each `as` name. A row with no part of its own on the point
    # of the name ends at the point. A build with an error can have such a row.
    last: dict[BuiltPointRef, list[NodeId]] = {}
    users: dict[tuple[int, str], set[BuiltPointRef]] = {}
    for sheet in built.sheets:
        for item in _items(sheet.blocks):
            if isinstance(item, BuiltEnd):
                continue
            if isinstance(item, BuiltRow):
                homes |= dict.fromkeys(item.points, sheet.number)
                pins = [at for x in item.items for ref in part_refs(x) for at in chain(*ref.pins)]
                for name in item.points:
                    own = [at.pin for at in pins if at.point in name.points]
                    last[name] = own or [*name.points]
            heads = item.items if isinstance(item, BuiltRow) else (*item.sources, item.ret)
            for name in (x for head in heads if head is not None for x in point_refs(head)):
                users.setdefault((sheet.number, name.name or ""), set()).add(name)
    wired = Counter(
        pin for wire in built.wires for pin in {wire.start, wire.end, *(wire.drawn or ())}
    )
    # Two sensors on a field box share a lead, and the build has its wire at one of them.
    found = [
        f"twice: {arrows_to[pin]} arrows give {pin}, which has {wired[pin]} wires"
        for pin in sorted(arrows_to.keys() & figured.keys())
        if arrows_to[pin] > max(1, wired[pin])
    ]
    # The texts that cite each arrow, by the page and the glyph of the arrow.
    citing: dict[tuple[str, int | None], set[str]] = {}

    def figure_words(page: Page, end: LineEnd, what: str) -> set[str]:
        """Return the reference to the figure of each device that *end* stands for a pin of."""
        due: dict[str, set[str]] = {}
        for pin in end.pins:
            if pin in figured:
                on = figured[pin]
                due.setdefault(pin.tag, set()).add(on.get(page.label) or next(iter(on.values())))
                if pin not in zones:
                    found.append(f"figure: {pin} prints no zone, and {what} stands for it")
        for tag, cited in due.items():
            if cited.isdisjoint(end.words):
                said = " ".join(end.words) or "nothing"
                found.append(f"figure: {what} reads {said}, and {tag} stands at {min(cited)}")
        return set().union(*due.values())

    for page, end in ends:
        what = f"{end.text} on page {page.label}"
        glyph = None if end.glyph is None else page.placed.grid.glyphs[end.glyph]
        symbol = glyph is not None and glyph.kind == "source"
        right = set() if symbol else figure_words(page, end, what)
        # The sheets, the point and the name of the arrow for each thing that the text stands for.
        due: list[tuple[set[int], NodeId | None, str | None]] = [
            (drawn[pin], points_of.get(pin), None)
            for pin in end.pins
            if pin not in figured and pin in drawn and page.label not in pages_of[pin]
            if pin in outputs or points_of.get(pin) not in rails
        ]
        name = end.text.partition(" / ")[0]
        points: set[NodeId | None] = set()
        if glyph is not None and glyph.kind in ("rail", "arrow", "point"):
            points = {
                port.point for at in cells_of(glyph) for port in page.placed.grid.cells[at].ports
            }
            # A right rail prints the wire number after the `as` name, such as "X1 1".
            for number in (numbers.get(point) for point in points):
                name = name.removesuffix(f" {number}")
            names = users.get((page.number, name), set())
            # A row that goes on past its name may print it nowhere at its end. Then the pins at
            # the end of the row show where it is.
            on_page = homes_on.get((page.number, name)) or set().union(
                *(pages_of.get(pin, ()) for each in names for pin in last.get(each, ()))
            )
            homed = {homes[each] for each in names if each in homes}
            # An error in the header of a row can leave its name on a rail. Each page names its rails.
            on_rail = any(isinstance(pin, RailId) for each in names for pin in last.get(each, ()))
            away = page.number not in homed or (not on_rail and page.label not in on_page)
            if names and away and all(each in homes for each in names):
                refs_to = [each for each in names if points & set(each.points)]
                # The name gives the place, so the pins that it lists give no other.
                due = [({homes[each]}, each.points[0], name) for each in refs_to]
        for on, point, called in due:
            to = [
                (word, other, arrow)
                for word in end.words
                for other, arrow, points in arrows.get(word, ())
                if other.number in on and point in points and called in (None, arrow.text)
            ]
            if not to:
                said = " ".join(end.words) or "nothing"
                found.append(f"sheet: {what} reads {said}, and names no arrow at {called or point}")
            elif len({word for word, *_ in to}) > 1:
                found.append(f"sheet: {what} names {len(to)} arrows at {called or point}")
            # Two arrows can stand in one zone. Then the one that refers back is the right one.
            here = xref.cite(end.at, style)
            back = [each for each in to if here in each[2].words]
            for word, other, arrow in back or to:
                right.add(word)
                citing.setdefault((other.label, arrow.glyph), set()).add(here)
        for word in end.words if not due else ():
            own = f"({page.label}-"
            here = xref.cite(end.at, style)
            # Both ends of a wrong pair refer to each other too, so the name and a point must agree.
            to = [
                (other, arrow)
                for other, arrow, at in arrows.get(word, ())
                if (other is page and all(each.startswith(own) for each in arrow.words))
                or (
                    other is not page and arrow.text == name and at & points and here in arrow.words
                )
            ]
            # Two arrows can stand in one zone here too. The one with the name of the text is right.
            to = [each for each in to if each[1].text == name] or to
            for other, arrow in [each for each in to if here in each[1].words] or to:
                right.add(word)
                citing.setdefault((other.label, arrow.glyph), set()).add(here)
        # A symbol can also cite its figure, or the part that moves it, as any other part does.
        if not symbol and (extra := [word for word in end.words if word not in right]):
            found.append(f"extra: {what} reads {' '.join(extra)}, which it does not stand for")
    for page, end, _ in (each for found_at in arrows.values() for each in found_at):
        what = f"the arrow {end.text} on page {page.label}"
        right = figure_words(page, end, what)
        cited = citing.get((page.label, end.glyph), set())
        if missing := sorted(cited - set(end.words)):
            found.append(f"back: {what} does not refer back to {' '.join(missing)}")
        if extra := [word for word in end.words if word not in cited | right]:
            found.append(f"extra: {what} reads {' '.join(extra)}, and no text there names it")
        if not end.words:
            found.append(f"arrow: {what} prints no reference")
    return found


def _items(
    items: Iterable[BuiltPower | BuiltRow | BuiltEnd],
) -> Iterator[BuiltPower | BuiltRow | BuiltEnd]:
    for item in items:
        yield item
        if not isinstance(item, BuiltEnd):
            yield from _items(item.body)


def ports(grid: Grid, glyph: Glyph) -> list[NodeId]:
    """Return the id of each pin on the cells of *glyph*, such as PLC1:X1."""
    return [
        port.pin for at in cells_of(glyph) for port in grid.cells[at].ports if port.pin is not None
    ]


def places_of(pages: Package) -> tuple[Places, Places]:
    """Return where *pages* draw each part and terminal, and where they draw each arrow.

    The first value holds the places by the name of the part, such as
    "C1.coil", or of the terminal, such as "PLC1:X1". The second holds the
    places of the arrows by side and pin, such as "to T1:X1" (`Glyph.cites`).
    An arrow of a page cut is not in it.
    """
    places: Places = {}
    arrows: Places = {}
    for page in pages.pages:
        put = page.placed
        grid = put.grid
        for index, glyph in enumerate(grid.glyphs):
            box = put.glyphs[index].box
            if glyph.kind in PART_KINDS and glyph.device is not None and glyph.part is not None:
                line = put.middle(glyph.track, glyph.column)[1]
                spot = xref.Spot(page.label, box.x + box.w / 2, box.y + box.h / 2, line)
                places.setdefault(f"{glyph.device}.{glyph.part}", []).append(spot)
        for index, stub, found in arrow_ends(grid):
            if found.pair is None:
                # An arrow that stands over its text ends before the middle of its cell.
                name = None if stub is None else grid.stubs[stub].name
                pins = put.glyphs[index].pins
                pin = next((pin for pin in pins if pin.name == name), pins[0])
                glyph = grid.glyphs[index]
                row = None if stub is None else put.middle(glyph.track, glyph.column)[1]
                spot = xref.Spot(page.label, pin.x, pin.y, row)
                for name in _joins(found):
                    arrows.setdefault(f"{found.side} {name}", []).append(spot)
        for figure in page.figures:
            for terminal in figure.terminals:
                name = f"{figure.device}:{terminal.pin}"
                places.setdefault(name, []).append(figures.spot(page.label, terminal))
    return places, arrows


def _joins(end: xref.End) -> list[NodeId]:
    """Return what joins *end* to the arrows at its other end: each pin of `Glyph.cites`."""
    return sorted(end.points)


def references_of(
    built: BuiltProject, pages: Package, style: Style = STYLE
) -> tuple[dict[tuple[str, str], list[Lines]], dict[tuple[str, NodeId], list[Named]]]:
    """Return what each reference of *pages* names.

    The first value holds the lines under each part, by (page, part). A
    part that a page draws twice has two lists. The second value holds
    what the text after each arrow names, by (page, pin).
    """
    moves = xref.Moves(built)
    places, arrows = places_of(pages)
    under: dict[tuple[str, str], list[Lines]] = {}
    after: dict[tuple[str, NodeId], list[Named]] = {}
    for page in pages.pages:
        grid = page.placed.grid
        for index, found in sorted(references(page).items()):
            glyph = grid.glyphs[index]
            if glyph.kind in PART_KINDS and not glyph.cites:
                assert glyph.device is not None
                key = (glyph.device, glyph.part or "")
                lines: Lines = []
                for entry in found:
                    if entry.contact is not None:
                        # A line of a contact list names each place that draws its contact.
                        among = [f"{glyph.device}.{entry.contact.part}"]
                        mark = "nc" if entry.contact.nc else "no"
                        lines += [
                            (mark, named(word, among, places, style)) for word in cites(entry.text)
                        ]
                        continue
                    if entry.mark == "figure" or page.placed.glyphs[index].names == "card":
                        # On an upright page, the reference from a PLC card to its figure has
                        # no mark.
                        among = [str(pin) for pin in ports(grid, glyph)]
                        words = cites(entry.text)
                        names = tuple(
                            sorted({n for word in words for n in named(word, among, places, style)})
                        )
                        if any(not named(word, among, places, style) for word in words):
                            names = ()
                        lines.append(("figure", names))
                        continue
                    lines.append(
                        (entry.mark, named(entry.text, candidates(key, moves), places, style))
                    )
                under.setdefault((page.label, f"{key[0]}.{key[1]}"), []).append(lines)
                continue
            own = refs.end(grid, index)
            if own is None or own.pair is not None:
                continue
            other = "from" if own.side == "to" else "to"
            among = [f"{other} {name}" for name in _joins(own)]
            # The arrow of an output can name the terminal of a figure too (`line_end_faults`).
            names = [
                name for at in cells_of(glyph) for p in grid.cells[at].ports for name in p.names
            ]
            figured = [str(name) for name in names if str(name) in places]
            words = [word for entry in found for word in cites(entry.text)]
            words = [word for word in words if not named(word, figured, places, style)]
            if figured and not words:
                continue
            got = tuple(name for word in words for name in named(word, among, arrows, style))
            for name in _joins(own):
                after.setdefault((page.label, name), []).append(got)
    return under, after


def unnamed_references(built: BuiltProject, pages: Package, style: Style = STYLE) -> list[str]:
    """Return each reference of *pages* that names nothing, and each reference that is missing.

    A reference names a place where its target is drawn. A zone can hold
    more than one thing that a reference can name, such as two terminals
    of one figure, so the place may hold others too. A reference is
    missing in two cases:

    - A part prints no line, and a page draws a part that it moves or
      the part that moves it.
    - An arrow prints no reference, and another page draws an arrow of the
      other side on one of its points. An `as` name whose own arrow is on
      its page needs none.
    """
    under, after = references_of(built, pages, style)
    found = [
        f"a reference under {part} on page {label} names nothing"
        for (label, part), each in under.items()
        for lines in each
        for _, names in lines
        if not names
    ]
    found += [
        f"the reference after the arrow of {point} on page {label} names no arrow"
        for (label, point), each in after.items()
        for names in each
        if not names
    ]
    return found + _missing_references(built, pages)


def _missing_references(built: BuiltProject, pages: Package) -> list[str]:
    """Return each part and each arrow of *pages* that prints no reference where it must."""
    moves = xref.Moves(built)
    places, arrows = places_of(pages)
    found: list[str] = []
    for page in pages.pages:
        grid = page.placed.grid
        printed = references(page)
        # Each `as` name that has an arrow on this page, with each pin of the arrow.
        named_here = {
            (found.name, pin)
            for _, _, found in arrow_ends(grid)
            if found.side == "to" and found.name is not None
            for pin in _joins(found)
        }
        for index, glyph in enumerate(grid.glyphs):
            entries = printed.get(index, [])
            if glyph.kind in PART_KINDS and glyph.device is not None and glyph.part is not None:
                drawn = [
                    name for name in candidates((glyph.device, glyph.part), moves) if name in places
                ]
                if drawn and not any(entry.mark != "figure" for entry in entries):
                    found.append(
                        f"{glyph.device}.{glyph.part} on page {page.label} prints no reference, "
                        f"and the pages draw {', '.join(drawn)}"
                    )
            own = refs.end(grid, index)
            if own is None or own.pair is not None:
                continue
            other = "from" if own.side == "to" else "to"
            # The arrow of an output cites the figure of a pin on the output in an entry of its own.
            cells = [grid.cells[at] for at in cells_of(glyph)]
            named_by = [str(name) for cell in cells for port in cell.ports for name in port.names]
            count = 1 + any(name in places for name in named_by if glyph.kind == "arrow")
            # An arrow on the page itself is in plain view, so a name there doesn't cite it.
            spots = [at for name in _joins(own) for at in arrows.get(f"{other} {name}", ())]
            if own.side == "from" and any((own.name, pin) in named_here for pin in _joins(own)):
                continue
            if len(entries) != count and any(at.sheet != page.label for at in spots):
                found.append(
                    f"the arrow of {glyph.text} on page {page.label} prints "
                    f"{len(entries)} references, and the other side has an arrow"
                )
    return found


def _first_rows(
    built: BuiltProject, pages: Package, style: Style
) -> dict[tuple[str, str], dict[str, str]]:
    """Return the reference to the first place on each page where a row draws each pin of a block.

    When no row draws a pin, each text at the end of a line that stands for the
    pin, such as "R3-A1", is a place of it (`line_ends`). Each pin maps the label of each page whose rows draw it to the first
    place there, with the pages in the order of the package. On a page,
    the places run from the top track down and then from left to right.
    """
    devices = figures.blocks(built)
    first: dict[tuple[str, str], dict[str, str]] = {}
    for page in pages.pages:
        put = page.placed
        glyphs = sorted(
            enumerate(put.grid.glyphs), key=lambda found: (found[1].track, found[1].column)
        )
        for index, glyph in glyphs:
            if glyph.kind in NAME_KINDS:
                continue
            box = put.glyphs[index].box
            for track, column in cells_of(glyph):
                # A box that spans several cells names each pin at its own line.
                flow, at = put.flow, put.middle(track, column)
                along = flow.along(box.x + box.w / 2, box.y + box.h / 2)
                spot = xref.Spot(page.label, *flow.xy(along, flow.across(*at)))
                for port in put.grid.cells[track, column].ports:
                    if port.pin is not None and (key := figures.block_pin(devices, port.pin)):
                        on = first.setdefault(key, {})
                        on.setdefault(page.label, xref.cite(spot, style))
    texts: dict[tuple[str, str], dict[str, str]] = {}
    for page in pages.pages:
        for end in line_ends(page):
            first_of = {pin.tag: pin for pin in reversed(end.pins) if pin.tag in devices}
            for pin in first_of.values():
                on = texts.setdefault((pin.tag, pin.pin), {})
                on.setdefault(page.label, xref.cite(end.at, style))
    return texts | first


def _named_by_rows(built: BuiltProject, style: Style) -> set[tuple[str, str]]:
    """Return each pin of a block that a row of a sheet names, before the cut sets any row aside."""
    devices = figures.blocks(built)
    found: set[tuple[str, str]] = set()
    for sheet in built.sheets:
        grid = composed(built, sheet, style)
        for glyph in grid.glyphs:
            if glyph.kind not in NAME_KINDS:
                found.update(
                    key for pin in ports(grid, glyph) if (key := figures.block_pin(devices, pin))
                )
    return found


def _on_line(p: Place, a: Place, b: Place) -> bool:
    """Say whether *p* lies on the level or upright line from *a* to *b*."""
    return (
        min(a[0], b[0]) - EPS <= p[0] <= max(a[0], b[0]) + EPS
        and min(a[1], b[1]) - EPS <= p[1] <= max(a[1], b[1]) + EPS
        and (abs(a[0] - b[0]) < EPS or abs(a[1] - b[1]) < EPS)
    )


def _meet(a: tuple[Place, Place], b: tuple[Place, Place]) -> bool:
    """Say whether two lines, each level or upright, touch or cross."""
    (ax1, ay1), (ax2, ay2) = a
    (bx1, by1), (bx2, by2) = b
    return (
        min(ax1, ax2) <= max(bx1, bx2) + EPS
        and min(bx1, bx2) <= max(ax1, ax2) + EPS
        and min(ay1, ay2) <= max(by1, by2) + EPS
        and min(by1, by2) <= max(ay1, ay2) + EPS
    )


def _whole(size: float, unit: float) -> bool:
    """Say whether *size* is a whole number of *unit*, but for a rounding error."""
    return abs(size / unit - round(size / unit)) < 1e-6


def box_faults(built: BuiltProject, pages: Package, style: Style = STYLE) -> list[str]:
    """Return each box of a device that *pages* draw at a wrong place, draw in part or leave out.

    *built* is the build as `ferrule.build` returns it.

    - A sheet draws the box of each device in its `show=`, in that order. A
      sheet with rows draws them on its first page, right of the rows.
    - A sheet "Devices" after the last sheet draws the box of each other device
      that has one, in the order of the tags. No such device, no such sheet.
    - On a sheet with no rows, each box stands under the last one, or at the top
      of a column right of every box before it, or at the top of the next page.
      The boxes of a column line up at their left side, to a grid unit.
    - A box has every terminal of its device once. Each side has its terminals
      in the order of the module.
    """
    blocks = figures.blocks(boxed(built)[0])
    whole = {d.tag: set(d.points) for d in built.devices if d.drawn_as == "block"}
    want = {sheet.number: [tag for tag in sheet.show if tag in blocks] for sheet in built.sheets}
    with_rows = {sheet.number for sheet in built.sheets if sheet.blocks}
    left = blocks.keys() - {tag for tags in want.values() for tag in tags}
    added = max(want, default=1) + 1
    if left:
        want[added] = sorted(left, key=name_order)
    # What has a box comes from the code under test. So compare it with the build for each device
    # whose type gives it a box.
    found = [
        f"the box of {tag} does not have the terminals of the build"
        for tag, pins in whole.items()
        if tag not in blocks or set(blocks[tag].points) != pins
    ]
    drawn: dict[int, list[Page]] = {}
    for page in pages.pages:
        drawn.setdefault(page.number, []).append(page)
    if list(drawn) != list(want):
        found.append(f"the pages are of the sheets {list(drawn)}, not {list(want)}")
    if left and any(page.title.partition(" (")[0] != "Devices" for page in drawn.get(added, ())):
        found.append(f"sheet {added} is not named Devices")
    for number, tags in want.items():
        own = drawn.get(number, [])
        got = [figure.device for page in own for figure in page.figures]
        if got != tags:
            found.append(f"sheet {number} draws the boxes {got}, not {tags}")
        if number not in with_rows:
            for page in own:
                found += _column_faults(page, style)
            continue
        if any(page.figures for page in own[1:]):
            found.append(f"sheet {number} has a box after its first page")
        rows = [glyph.box.x + glyph.box.w for page in own[:1] for glyph in page.placed.glyphs]
        found += [
            f"the box of {figure.device} on page {page.label} stands in the rows"
            for page in own[:1]
            for figure in page.figures
            if rows and figure.ink.x < max(rows) - EPS
        ]
    for page in pages.pages:
        for figure in page.figures:
            device = blocks[figure.device]
            what = f"the box of {figure.device} on page {page.label}"
            if sorted(t.pin for t in figure.terminals) != sorted(device.points):
                found.append(f"{what} does not have each terminal once")
            for side, listed in (device.sides or {"west": tuple(device.points)}).items():
                mine = [t for t in figure.terminals if t.side == side]
                mine.sort(key=lambda t: (t.y, t.x))
                if [t.pin for t in mine] != [pin for pin in listed if pin in device.points]:
                    found.append(f"the {side} side of {what} is not in the order of the module")
    return found


def _column_faults(page: Page, style: Style) -> list[str]:
    """Return each figure of *page*, a page with no rows, that stands in no column."""
    found: list[str] = []
    room, unit = Frame(style).inner, style.grid
    before: list[figures.FigurePlace] = []
    for figure in page.figures:
        ink = figure.ink
        what = f"the box of {figure.device} on page {page.label}"
        if before:
            last, top = before[-1].ink, before[0].ink.y
            under = abs(ink.x - last.x) < unit and ink.y > last.y + last.h
            beside = abs(ink.y - top) < unit and ink.x > max(f.ink.x + f.ink.w for f in before)
            if not under and not beside:
                found.append(f"{what} is neither under the last one nor at the top of a column")
        elif ink.x > room.x + (CLEAR + 1) * unit or ink.y > room.y + (CLEAR + 1) * unit:
            found.append(f"{what} is not at the top left of the page")
        before.append(figure)
    return found


def figure_faults(built: BuiltProject, pages: Package, style: Style = STYLE) -> list[str]:
    """Return what is wrong with the figures of *pages* and with the references to them.

    - Each terminal whose pin a row draws prints the reference to the
      first place on the figure's own page where a row draws the pin, or
      else to the first place in the package. A terminal whose pin no row
      draws prints no zone, or "(not drawn)" when a row that the cut sets
      aside names the pin.
    - Each jumper has a dot on the stub of each pin that it joins, and
      each such pin is on the jumper's point. A fitted link of the device
      joins each pair of them. The link touches no other stub.
    - The reference with the mark of a figure, under a part of a block, names
      the first pin of the part on the figure on its own page, or else on the
      first figure of the device.
    - The body, each terminal, each stub and each jumper of a figure stand
      a whole number of grid units right of and below the corner of the
      room of the rows.
    """
    found: list[str] = []
    blocks = figures.blocks(built)
    first = _first_rows(built, pages, style)
    in_rows = _named_by_rows(built, style)
    rows = Frame(style).rows
    unit = style.pitch.unit
    # The reference to each pin of a block on each page whose figure draws it.
    on: dict[NodeId, dict[str, str]] = {}
    for page in pages.pages:
        for figure in page.figures:
            for terminal in figure.terminals:
                pin = PinId(figure.device, terminal.pin)
                on.setdefault(pin, {})[page.label] = xref.cite(
                    figures.spot(page.label, terminal), style
                )
    for page in pages.pages:
        drawn = {each.device: each for each in drawn_figures(draw(built, page), style)}
        for figure in page.figures:
            what = f"the figure of {figure.device} on page {page.label}"
            for terminal in figure.terminals:
                key = (figure.device, terminal.pin)
                zone = terminal.zone
                if key not in first:
                    # A row that the cut sets aside names the pin, and no page draws it.
                    unplaced = key in in_rows and zone is not None and zone.text == xref.NOT_DRAWN
                    if zone is not None and not unplaced:
                        found.append(
                            f"{terminal.pin} of {what} reads {zone.text}, and no row draws it"
                        )
                elif zone is None:
                    found.append(f"{terminal.pin} of {what} prints no zone, and a row draws it")
                else:
                    # A row on the figure's own page first, else the first row of the package.
                    places = first[key]
                    want = places.get(page.label, next(iter(places.values())))
                    if zone.text != want:
                        found.append(f"{terminal.pin} of {what} reads {zone.text}, not {want}")
            places = [
                (figure.box.x, figure.box.y),
                (figure.box.x + figure.box.w, figure.box.y + figure.box.h),
            ]
            for terminal in figure.terminals:
                places += [(terminal.x, terminal.y), terminal.face(style)]
                if terminal.point is not None:
                    places.append(terminal.end(style))
            for jumper in figure.jumpers:
                places += [*jumper.ends, *jumper.dots, *jumper.hops]
            if not all(_whole(x - rows.x, unit) and _whole(y - rows.y, unit) for x, y in places):
                found.append(f"{what} stands off the grid of the rows")
            shapes = drawn.get(figure.device)
            if shapes is None:
                found.append(f"{what} is not drawn")
                continue
            found += _jumper_faults(built, what, figure.device, shapes.pins, shapes.jumpers)
        put = page.placed
        grid = put.grid
        printed = references(page)
        for index, glyph in enumerate(grid.glyphs):
            entries = printed.get(index, [])
            if glyph.kind in PART_KINDS and glyph.device in blocks:
                if not entries:
                    found.append(f"{glyph.text} on page {page.label} prints no reference")
                for entry in entries:
                    if entry.mark != "figure":
                        continue
                    spots = next(on[pin] for pin in ports(grid, glyph) if pin in on)
                    want = spots.get(page.label, next(iter(spots.values())))
                    if entry.text != want:
                        found.append(
                            f"{glyph.text} on page {page.label} reads {entry.text}, not {want}"
                        )
    return found


def _jumper_faults(
    built: BuiltProject, what: str, device: str, pins: Iterable[DrawnPin], jumpers: Iterable
) -> list[str]:
    """Return what is wrong with the jumpers that a figure of *device* draws."""
    found: list[str] = []
    mine = [pin for pin in pins if pin.pin.startswith(f"{device}:")]
    for jumper in jumpers:
        joined = [
            pin
            for pin in mine
            if any(_on_line(dot, a, b) for dot in jumper.dots for a, b in pin.stubs)
        ]
        if len(joined) < 2 or len(joined) != len(jumper.dots):
            found.append(f"a jumper of {what} has {len(jumper.dots)} dots on {len(joined)} stubs")
        for pin in joined:
            if pin.point is None or pin.point != jumper.point:
                found.append(f"a jumper of {what} on {jumper.point} has a dot on {pin.pin}")
        together = {pin.pin.partition(":")[2] for pin in joined}
        for name in sorted(together):
            if not any(
                link.device == device
                and link.fitted
                and name in link.pins
                and set(link.pins) <= together
                for link in built.links
            ):
                found.append(f"a jumper of {what} joins {name}, and no fitted link does")
        for pin in mine:
            if pin not in joined and any(
                _meet(link, stub) for link in jumper.links for stub in pin.stubs
            ):
                found.append(f"a jumper of {what} touches the stub of {pin.pin}")
    return found


def cut_faults(pages: Package, style: Style = STYLE) -> list[str]:
    """Return each arrow or name of a page cut whose reference is missing or names no place.

    Each arrow or name of a cut prints one reference. It names the arrow
    or the name at the other end of its line: a glyph of the cut on the
    page that it names, which names this page back and is on a point of
    the same line.
    """
    found: list[str] = []
    ends: dict[str, list[tuple[str | None, frozenset[NodeId], str]]] = {}
    for page in pages.pages:
        put = page.placed
        grid = put.grid
        for glyph in grid.glyphs:
            if glyph.kind in CUT_KINDS:
                points = frozenset(
                    port.point
                    for at in cells_of(glyph)
                    for port in grid.cells[at].ports
                    if port.point
                )
                spot = xref.Spot(page.label, *put.middle(glyph.track, glyph.column))
                ends.setdefault(page.label, []).append((glyph.page, points, xref.cite(spot, style)))
    for page in pages.pages:
        grid = page.placed.grid
        printed = references(page)
        for index, glyph in enumerate(grid.glyphs):
            if glyph.kind not in CUT_KINDS:
                continue
            entries = printed.get(index, [])
            if len(entries) != 1:
                found.append(
                    f"the {glyph.kind} of {glyph.text} on page {page.label} prints "
                    f"{len(entries)} references"
                )
            points = frozenset(
                port.point for at in cells_of(glyph) for port in grid.cells[at].ports if port.point
            )
            there = {
                cite
                for back, others, cite in ends.get(glyph.page or "", [])
                if back == page.label and others & points
            }
            for entry in entries:
                if entry.text not in there:
                    found.append(
                        f"the {glyph.kind} of {glyph.text} on page {page.label} reads "
                        f"{entry.text}, which names no end of its line on page {glyph.page}"
                    )
    return found


def idle_rails(built: BuiltProject, found: Grid) -> list[str]:
    """Return a sentence for each name and each symbol on *found* that starts a block and has no line.

    A reader takes it to mean that something connects there, and nothing
    does. The function also reports each other name of a rail or of an `as`
    point that no line ends at. A drawing that the build rejects can keep a
    name left of the rows, because the name is all that the page draws of the
    source (`_Composer._needless`).
    """
    faults: list[str] = []
    for glyph in found.glyphs:
        at = glyph.track, glyph.column
        left = glyph.column < found.rail
        if glyph.kind not in ("rail", "point", "arrow", "source") or (built.errors and left):
            continue
        if not any(found.cells[each].sides for each in cells_of(glyph)):
            faults.append(
                f"the {glyph.kind} {glyph.text!r} at {at} of page {found.label} has no line"
            )
    return faults


def earth_faults(built: BuiltProject, pages: Package) -> list[str]:
    """Return each earth mark whose name is wrong.

    A mark has the name of its rail beside it only when the project has
    several earth rails, and then it names the rail of its stub. When the
    wire of its pin goes to the pin of a block, it always names that pin.
    """
    blocks = figures.blocks(built)
    pins = {
        end: far
        for wire in built.wires
        for end, far in ((wire.start, wire.end), (wire.end, wire.start))
        if isinstance(far, PinId) and far.tag in blocks
    }
    earths = {rail.name for rail in built.rails if rail.earth}
    points = {point.id: point.name for point in built.points}
    found: list[str] = []
    for page in pages.pages:
        put = page.placed
        grid = put.grid
        names = {
            entry.at.glyph: entry.text
            for entry in put.entries
            if entry.layer == "stubs" and isinstance(entry.at, AtSlot) and entry.at.name == "rail"
        }
        # A return stub prints the name of its point in the slot of the rail's name. No symbol
        # of the sets has a pin for both stubs, so the text in the slot is the earth rail's.
        returns = {stub.glyph for stub in grid.stubs if stub.name == "return"}
        for stub in grid.stubs:
            if stub.name != "earth":
                continue
            assert stub.glyph not in returns, grid.glyphs[stub.glyph].text
            text = names.get(stub.glyph, "")
            point = stub.to.point
            rail = (points.get(point) if point is not None else None) or ""
            want = rail if len(earths) > 1 else ""
            for port in stub.pins:
                if port.pin is not None and (far := pins.get(port.pin)) is not None:
                    want = f"{far.tag}-{far.pin}"
            if text != want:
                found.append(
                    f"the earth mark of {grid.glyphs[stub.glyph].text} on page {page.label} "
                    f"reads {text!r}, not {want!r}"
                )
    return found


def silent_faults(pages: Package) -> list[str]:
    """Return each entry of a slot that has a text and prints nothing.

    A slot with `into` gives its text to the slot it names, which prints
    both as one, such as "TB4-1". It prints nothing itself only when an
    entry of its glyph stands in that slot.
    """
    found: list[str] = []
    for page in pages.pages:
        put = page.placed
        taken = {
            (entry.at.glyph, entry.at.name) for entry in put.entries if isinstance(entry.at, AtSlot)
        }
        prints = {each.entry for each in put.puts if each.texts}
        for index, entry in enumerate(put.entries):
            if not isinstance(entry.at, AtSlot) or not entry.text or index in prints:
                continue
            into = put.slot(entry.at).into
            if into is not None and not entry.apart and (entry.at.glyph, into) in taken:
                continue
            glyph = put.grid.glyphs[entry.at.glyph]
            found.append(
                f"the {entry.at.name} text {entry.text!r} of {glyph.text} on page {page.label} "
                "prints nothing"
            )
    return found


def package_faults(
    built: BuiltProject, pages: Package, style: Style = STYLE, *, references: bool = True
) -> list[str]:
    """Return what every check of this module finds wrong with *pages*.

    *built* is the build as `ferrule.build` returns it. The checks read it
    with the figure of each device that no row draws, as `package()` does.
    *references* says whether to check which references the pages print, and where.
    """
    faults = box_faults(built, pages, style)
    built = boxed(built)[0]
    said = (
        [*unnamed_references(built, pages, style), *line_end_faults(built, pages, style)]
        if references
        else []
    )
    return [
        *said,
        *faults,
        *figure_faults(built, pages, style),
        *cut_faults(pages, style),
        *(fault for page in pages.pages for fault in idle_rails(built, page.placed.grid)),
        *earth_faults(built, pages),
        *silent_faults(pages),
        *spare_faults(pages),
        *(fault for page in pages.pages for fault in line_faults(page.placed)),
        *chevron_faults(pages),
        *lead_faults(built, pages, style),
        *core_faults(built, pages),
        *tag_faults(built, pages),
        *pitch_faults(built, pages),
        *room_faults(built, pages),
        *address_faults(built, pages),
        *weight_faults(built, pages, style),
        *location_faults(built, pages, style),
    ]


def location_faults(built: BuiltProject, pages: Package, style: Style = STYLE) -> list[str]:
    """Return what the boxes around locations hold that they may not hold, or lack, as sentences.

    Each symbol of a device or a terminal outside the panel stands inside
    one box, and the box prints the name of its location. No box touches
    any other symbol, a name of a rail or an arrow, or another box. The texts in
    a box are its name and those of its symbols, and no text of the page stands
    on a side. A line crosses a side only along a row of a symbol in the box, so
    no line of another row runs through it.

    The check reads the drawn boxes and the locations of the build. It
    doesn't ask `ferrule.grid.locations`, which finds the boxes.
    """
    places = {each.tag: each.location for each in (*built.devices, *built.strips)}
    out: list[str] = []
    for page in pages.pages:
        put, start = page.placed, f"page {page.label}: "
        items = draw(built, page).items
        boxes = [
            (" ".join(text.text for text in _texts(group.items)), shape)
            for group in _groups(items)
            if "location" in dict(group.data)
            for shape in group.items
            if isinstance(shape, Polyline)
        ]
        frames = [(name, _bounds(shape)) for name, shape in boxes]
        for (name, one), (other, two) in combinations(frames, 2):
            if not _apart(one, two):
                out.append(f"{start}a box of {name} touches a box of {other}")
        held: list[set[int]] = [set() for _ in frames]
        for index, (glyph, sym) in enumerate(zip(put.grid.glyphs, put.glyphs, strict=True)):
            symbol = glyph.cable is None and (
                glyph.kind not in NAME_KINDS or glyph.joins is not None
            )
            at = places.get(glyph.device or "") if symbol and built.panels else None
            wanted = at if at is not None and at not in built.panels else None
            touched = [n for n, (_, box) in enumerate(frames) if not _apart(box, sym.box)]
            for n in touched:
                name, box = frames[n]
                if name != wanted:
                    out.append(f"{start}a box of {name} touches {glyph.text}, which is in {at}")
                elif not _inside(box, sym.box):
                    out.append(f"{start}a box of {name} cuts {glyph.text}")
                else:
                    held[n].add(index)
            if wanted is not None and len(touched) != 1:
                out.append(f"{start}{glyph.text} in {wanted} stands in {len(touched)} boxes")
        lines, texts = wires(put), [(text.text, fonts.box(text, style)) for text in _texts(items)]
        for n, (name, box) in enumerate(frames):
            if not held[n]:
                out.append(f"{start}a box of {name} is empty")
            tracks = {track for index in held[n] for track, _ in cells_of(put.grid.glyphs[index])}
            # The letter in a symbol, such as the "M" of a motor, is part of the symbol.
            mine = [text for index in held[n] for text in _texts(put.glyphs[index].shapes)]
            for each in put.puts:
                at = put.entries[each.entry].at
                if at.glyph in held[n] if isinstance(at, OnGlyph) else isinstance(at, AtBox):
                    mine += each.texts
            own = [(text.text, fonts.box(text, style)) for text in mine]
            for text, around in texts:
                if _inside(box, around) and (text, around) not in own:
                    out.append(f"{start}{text!r} stands in a box of {name}, and is not of the box")
            for side in _edges(box):
                for text, around in texts:
                    if not _apart(side, around):
                        out.append(f"{start}{text!r} stands on a side of a box of {name}")
                for line, _, at in lines:
                    if _apart(side, line) or put.grid.cells[at].glyph in held[n]:
                        continue
                    if style.circuits.along(line.w, line.h) <= EPS or at[0] not in tracks:
                        out.append(f"{start}a line at {at} runs through a box of {name}")
    return out


def _groups(items: Iterable[Item]) -> Iterator[Group]:
    """Yield each group of *items*, with the groups inside it."""
    for item in items:
        if isinstance(item, Group):
            yield item
            yield from _groups(item.items)


def _texts(items: Iterable[Item]) -> Iterator[Text]:
    """Yield each text of *items*, without those of the border."""
    for item in items:
        if isinstance(item, Text):
            yield item
        elif isinstance(item, Group) and "border" not in item.classes:
            yield from _texts(item.items)


def _bounds(shape: Polyline) -> Box:
    """Return the box around the points of *shape*."""
    xs, ys = [x for x, _ in shape.points], [y for _, y in shape.points]
    return Box(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def _edges(box: Box) -> tuple[Box, ...]:
    """Return the four sides of *box*, each as a box with no width or no height."""
    return (
        replace(box, h=0.0),
        replace(box, y=box.y + box.h, h=0.0),
        replace(box, w=0.0),
        replace(box, x=box.x + box.w, w=0.0),
    )


def _inside(outer: Box, inner: Box) -> bool:
    """Say whether *inner* stands inside *outer*."""
    return (
        outer.x <= inner.x
        and outer.y <= inner.y
        and inner.x + inner.w <= outer.x + outer.w
        and inner.y + inner.h <= outer.y + outer.h
    )


def room_faults(built: BuiltProject, pages: Package) -> list[str]:
    """Return each text with no room that the page does not report, as a sentence.

    `ferrule.grid.overlaps.overlaps()` finds a text on another text, on a
    symbol or on a line, and `ferrule.figures.crowded()` does so in a
    figure. The page reports each one. The name of a pin inside a box
    stands inside the box, which neither of the two looks at.

    The build finds its overlaps with those functions too, so the count
    can't show what both miss. `unsaid()` compares the texts of the drawn
    page with no help from them.
    """
    out: list[str] = []
    for page in pages.pages:
        put = page.placed
        # A line of text has one warning for each symbol that it stands on, which names each letter
        # of the symbol that it meets.
        found = overlaps(put)
        count = sum(each.glyph is None for each in found)
        count += len(
            {(each.entry, each.glyph, each.text) for each in found if each.glyph is not None}
        )
        count += sum(len(figures.crowded(f, put.style)) for f in page.figures)
        out += unsaid(built, page, pages)
        start = f"on page {page.label}, "
        said = [f.problem for f in pages.findings if f.code == "page-crowded"]
        if (told := sum(crowds(s) and s.startswith(start) for s in said)) < count:
            out.append(f"page {page.label} has {count} overlaps and reports {told}")
        for each in put.puts:
            at = put.entries[each.entry].at
            if not isinstance(at, AtSlot) or at.name not in ("pin", "address"):
                continue
            if at.pin in ("earth", "return"):
                continue
            sym = put.glyphs[at.glyph]
            if sym.names not in ("inside", "card"):
                continue
            faces = [s for s in sym.shapes if isinstance(s, Rect)]
            if sym.names == "card" and (edge := card_edge(sym)) is not None:
                faces.append(edge)
            for text in each.texts:
                box = fonts.box(text, put.style)
                box = replace(box, h=text.y - box.y)
                if not any(_holds(face, box) for face in faces):
                    out.append(
                        f"{text.text!r} of {put.grid.glyphs[at.glyph].text} on page {page.label}"
                        " stands outside its box"
                    )
    return out


def crowds(problem: str) -> bool:
    """Say whether *problem* says that a text stands on another thing, or too close to one."""
    return any(f" {fonts.stands(touches)} " in problem for touches in (True, False))


def card_edge(sym: symbols.Symbol) -> Rect | None:
    """Return the outline of a PLC card, or None when no terminal opens its edge.

    The edge is open at each terminal, so it is drawn in pieces. Each piece
    runs level or upright, and the arms of a plug's chevron do not.
    """
    points = [
        p
        for s in sym.shapes
        if isinstance(s, Polyline)
        and all(math.isclose(a[0], b[0]) or math.isclose(a[1], b[1]) for a, b in pairwise(s.points))
        for p in s.points
    ]
    if not points:
        return None
    (left, right), (top, foot) = ((min(v), max(v)) for v in zip(*points, strict=True))
    return Rect(left, top, right - left, foot - top)


def address_faults(built: BuiltProject, pages: Package) -> list[str]:
    """Return each PLC address of a card that is missing, extra or not on the line of its own pin.

    The own pins of a channel are those that no other channel with an
    address has, so the common of a group is none. The pins of a line come
    from its cell, and the line of a text from its place on the page.
    """
    out: list[str] = []
    channels = {d.tag: [p for p in d.parts if p.address is not None] for d in built.devices}
    for page in pages.pages:
        put = page.placed
        for index, (glyph, sym) in enumerate(zip(put.grid.glyphs, put.glyphs, strict=True)):
            if sym.names != "card":
                continue
            lines = [
                (put.flow.across(*put.middle(*at)), put.grid.cells[at]) for at in cells_of(glyph)
            ]
            printed: Counter[tuple[int | None, str]] = Counter()
            for each in put.puts:
                at = put.entries[each.entry].at
                if isinstance(at, AtSlot) and (at.glyph, at.name) == (index, "address"):
                    for text in each.texts:
                        _, _, first, last = put.flow.spans(fonts.box(text, put.style))
                        on = (i for i, (across, _) in enumerate(lines) if first < across < last)
                        printed[next(on, None), text.text] += 1
            parts = channels.get(glyph.device or "", [])
            for part in parts:
                assert part.address is not None
                own = set(part.pins) - {pin for p in parts if p is not part for pin in p.pins}
                held = [
                    i
                    for i, (_, cell) in enumerate(lines)
                    if any(isinstance(p.pin, PinId) and p.pin.pin in own for p in cell.ports)
                ]
                found = [(i, part.address) for i in held if printed[i, part.address]]
                if held and len(found) != 1:
                    out.append(
                        f"{part.address} of {glyph.text} on page {page.label} is on {len(found)} of"
                        " the lines of its pins, not on one"
                    )
                printed.subtract(found)
            for (_, text), count in printed.items():
                if count > 0:
                    out.append(
                        f"{text} of {glyph.text} on page {page.label} is not on the line of its pin"
                    )
    return out


def unsaid(built: BuiltProject, page: Page, pages: Package) -> list[str]:
    """Return touching or too-close texts of *page* when no finding of the page names both.

    It reads each text that the page draws, in the rows and in the
    figures. It leaves out the border and the title block, which have
    checks of their own.
    """

    def texts(item: Item) -> Iterator[Text]:
        if isinstance(item, Text):
            yield item
        elif isinstance(item, Group) and item.classes != ("border",):
            for each in item.items:
                yield from texts(each)

    style = page.placed.style
    # Full font boxes include empty descent below text with no hanging
    # letters. Match the placer: measure ink and require the clear gap to
    # every other text, including text outside the grid's placed entries.
    drawn = [
        (t.text, fonts.ink(t, style), fonts.clear(t, style))
        for item in draw(built, page).items
        for t in texts(item)
    ]
    said = [
        f.problem
        for f in pages.findings
        if f.code == "page-crowded" and f.problem.startswith(f"on page {page.label}, ")
    ]
    return [
        f"{a!r} {fonts.stands(not _apart(one, two))} {b!r} on page {page.label},"
        " and no finding names them"
        for (a, one, one_room), (b, two, two_room) in combinations(drawn, 2)
        if (not _apart(one_room, two) or not _apart(two_room, one))
        and not any(f'"{a}"' in s and f'"{b}"' in s for s in said)
    ]


def _holds(outer: Rect, box: Box) -> bool:
    """Say whether *box* stands inside the rectangle *outer*."""
    return (
        outer.x <= box.x
        and outer.y <= box.y
        and box.x + box.w <= outer.x + outer.w
        and box.y + box.h <= outer.y + outer.h
    )


def weight_faults(built: BuiltProject, pages: Package, style: Style = STYLE) -> list[str]:
    """Return each place where a connected line changes its pen, as a sentence.

    Sam: "we never make step changes on Connected lines." Two things must
    hold on each page. Every solid line that ends on another solid line
    has the width of that line. And the ink of each symbol at each of its
    pins has the width of a wire. So a wire keeps its pen through a
    terminal, a chevron, a capsule and a slash, and into a symbol. The stub
    of a spare core ends at a pin of its capsule, so it has that width too.

    The check leaves out a dashed line, which is a mechanical link or a
    shield, and the lines of the border. It leaves out the rules between
    the cells of a strip's table too, because they carry no connection. But
    no line of a wire, a point or a terminal may be dashed, and neither may
    a stub or a jumper of a figure, because those lines carry a connection.
    """
    out: list[str] = []
    wire = style.pens.line.width
    for page in pages.pages:
        items = draw(built, page).items
        out += [
            f"page {page.label}: a connected line draws dashed, in the role {shape.role}"
            for shape in _strokes(_connected(items))
            if not _width(shape, style)
        ]
        drawn = [s for s in _strokes(items) if _width(s, style)]
        # Only two lines of different widths can break the rule, and few lines differ from a wire.
        fine = [s for s in drawn if _width(s, style) != wire]
        full = [s for s in drawn if _width(s, style) == wire]
        for some, others in ((fine, drawn), (full, fine)):
            for shape in some:
                for x, y in _tips(shape):
                    for other in others:
                        if _width(other, style) != _width(shape, style) and inked([other], x, y):
                            out.append(
                                f"page {page.label}: a {shape.role} line meets a {other.role}"
                                f" line of another width at ({x:.1f}, {y:.1f})"
                            )
        for glyph, sym in zip(page.placed.grid.glyphs, page.placed.glyphs, strict=True):
            leads = [stub.lead for stub in (sym.earth, sym.ret) if stub is not None]
            for pin in sym.pins:
                for shape in (*sym.shapes, *leads):
                    if isinstance(shape, Text) or not inked([shape], pin.x, pin.y):
                        continue
                    if _width(shape, style) != wire:
                        out.append(
                            f"page {page.label}: {glyph.text} draws its pin {pin.name} of line"
                            f" {pin.line} in the role {shape.role}, off the pen of a wire"
                        )
    return out


CONNECTED = frozenset({"wire", "point", "terminal", "pin", "jumper"})
"""The class of each group of a page whose lines all carry a connection. The last two are on a figure."""


def _connected(items: Iterable[Item]) -> Iterator[Group]:
    """Yield each outermost group of *items* whose lines all carry a connection (`CONNECTED`)."""
    for item in items:
        if isinstance(item, Group):
            if CONNECTED.isdisjoint(item.classes):
                yield from _connected(item.items)
            else:
                yield item


def _strokes(items: Iterable[Item]) -> Iterator[Shape]:
    """Yield each line and outline of *items*, without the border and the rules of a strip's table."""
    for item in items:
        if isinstance(item, Group):
            if "strip" in item.classes:
                yield from (s for s in _strokes(item.items) if s.role != "grid")
            elif "border" not in item.classes:
                yield from _strokes(item.items)
        elif not isinstance(item, Text):
            yield item


def _width(shape: Shape, style: Style) -> float:
    """Return the width of the pen of *shape*, or 0 for a dashed one."""
    assert not isinstance(shape, Text)
    pen = style.pens[shape.role]
    return 0.0 if pen.dash is not None else pen.width


def _tips(shape: Shape) -> tuple[tuple[float, float], ...]:
    """Return the two ends of a line or an arc, or nothing for a closed shape."""
    match shape:
        case Line():
            return (shape.x1, shape.y1), (shape.x2, shape.y2)
        case Polyline():
            return shape.points[0], shape.points[-1]
        case Arc():
            turns = (math.radians(shape.start), math.radians(shape.end))
            return tuple(
                (shape.cx + shape.r * math.cos(a), shape.cy + shape.r * math.sin(a)) for a in turns
            )
        case _:
            return ()


@dataclass(frozen=True)
class FreeRun:
    """The free pins of one ZIPLink cable on tracks of a page that stand close under each other.

    `pins` has the tracks from top to bottom, each with the module
    terminal that the page draws there and the index of its glyph. The
    value is None where the page draws no terminal.
    """

    tag: str
    sheet: int
    pins: dict[int, tuple[TerminalId, int] | None]


def free_runs(built: BuiltProject, page: Page) -> list[FreeRun]:
    """Return each run of free pins of *page* (`BuiltProject.free_pins`).

    A cut can leave a page with the cores of the pins, with the module's
    terminals or with the card's pins. So a pin stands on the track where
    the page draws any of the three.
    """
    grid = page.placed.grid
    cores: dict[NodeId, int] = {}
    others: dict[NodeId, int] = {}
    terminals: dict[NodeId, int] = {}
    for (track, _), cell in grid.cells.items():
        if cell.glyph is None or grid.glyphs[cell.glyph].kind in NAME_KINDS:
            continue
        glyph = grid.glyphs[cell.glyph]
        for port in cell.ports:
            if port.pin is None:
                continue
            (cores if glyph.cable is not None else others)[port.pin] = track
            # A row can draw the terminal too, where it starts from it.
            if glyph.kind == "derived" and isinstance(port.pin, TerminalId):
                terminals[port.pin] = cell.glyph
    found: list[FreeRun] = []
    for cable in built.free_pins:
        on: dict[int, tuple[TerminalId, int] | None] = {}
        for pin in cable.pins:
            # A module that is no strip has a pin of its own there, which marks no terminal.
            terminal = pin.terminal if isinstance(pin.terminal, TerminalId) else None
            screw = terminals.get(terminal) if terminal is not None else None
            track = cores.get(pin.core)
            if track is None and screw is not None:
                track = grid.glyphs[screw].track
            if track is None and pin.card is not None:
                track = others.get(pin.card)
            if track is not None:
                on[track] = (
                    (terminal, screw) if terminal is not None and screw is not None else None
                )
        # A pin of the cable that the page draws on no track, such as the empty place in a
        # card's connector, does not end the run.
        last: int | None = None
        for track in sorted(on):
            if last is None or any(t.kind != "close" for t in grid.tracks[last + 1 : track + 1]):
                found.append(FreeRun(cable.tag, cable.sheet, {}))
            found[-1].pins[track] = on[track]
            last = track
    return found


def tag_faults(built: BuiltProject, pages: Package) -> list[str]:
    """Return each module terminal of a free pin that prints the wrong texts, as a sentence.

    The first terminal of each run on a page prints the tag of its module
    and its own marking. Each terminal under it prints only its marking.
    So each marking on a page leads to a tag on the same page. A page
    whose cut left the terminals on another page has no marking to check.
    """
    out: list[str] = []
    for page in pages.pages:
        put = page.placed
        prints: dict[int, list[str]] = {}
        for each in put.puts:
            entry = put.entries[each.entry]
            if isinstance(entry.at, AtSlot):
                prints.setdefault(entry.at.glyph, []).extend(text.text for text in each.texts)
        for run in free_runs(built, page):
            for k, (terminal, glyph) in enumerate(filter(None, run.pins.values())):
                tag, marking = terminal.tag, terminal.marking
                said = sorted(prints.get(glyph, []))
                want = [[marking]] if k else [sorted([tag, marking]), [f"{tag}-{marking}"]]
                if said not in want:
                    out.append(
                        f"the free terminal {terminal} on page {page.label} prints {said}, "
                        f"not {want[0]}"
                    )
    return out


def pitch_faults(built: BuiltProject, pages: Package) -> list[str]:
    """Return each two free pins that stand the wrong distance apart, as a sentence.

    The pins of one cable have one pitch on all the pages of the sheet,
    so the lines of two pages side by side stand equally far apart. Each
    text of one line keeps `Style.line_clear` from what stands next to
    it at the other line: a text, a module terminal, other ink of one core
    in a capsule, or the line itself. One grid unit less would break that
    somewhere on the pages, so the pins take no more room than their texts
    need. The lines of an upright page stand side by side, so the check
    counts across the lines. It does not read a shape over several lines,
    such as the outline of a capsule.

    The pitch is set before the cut, when the name at the start of a line
    has no reference yet. A reference later moves the name away from the name
    at the next line. So the check for too much room reads two such names as
    names that stand beside each other.
    """
    out: list[str] = []
    # The pitches of each cable on a sheet, and the least gap between the texts of two pins.
    pitches: dict[tuple[str, int], set[float]] = {}
    gaps: dict[tuple[str, int], list[float]] = {}
    for page in pages.pages:
        put = page.placed
        st, grid = put.style, put.grid
        # Where each text starts and ends along the lines, and then across them.
        texts: dict[int, list[tuple[float, float, float, float]]] = {}
        for each in put.puts:
            at = put.entries[each.entry].at
            if not isinstance(at, AtSlot | AtLead):
                continue
            glyph = grid.glyphs[at.glyph]
            named = isinstance(at, AtLead) or at.name in ("pin", "address")
            if glyph.across or (glyph.lines > 1 and not named):
                continue
            line = 0 if glyph.lines == 1 else at.line
            boxes = [put.flow.spans(fonts.box(text, st)) for text in each.texts]
            texts.setdefault(glyph.track + line, []).extend(boxes)
        ink = {track: list(boxes) for track, boxes in texts.items()}
        # Where the name at the start of each line starts and ends across the lines.
        names: dict[tuple[int, int], tuple[float, float]] = {}
        for each in put.puts:
            at = put.entries[each.entry].at
            if isinstance(at, AtSlot) and put.entries[each.entry].layer != "references":
                glyph = grid.glyphs[at.glyph]
                if glyph.kind in NAME_KINDS and glyph.lines == 1 and not glyph.across:
                    boxes = [put.flow.spans(fonts.box(text, st)) for text in each.texts]
                    names[glyph.track, glyph.column] = (
                        min(b[2] for b in boxes),
                        max(b[3] for b in boxes),
                    )
        for index, glyph in enumerate(grid.glyphs):
            if glyph.kind in NAME_KINDS or glyph.across:
                continue
            if glyph.lines == 1:
                ink.setdefault(glyph.track, []).append(put.flow.spans(put.glyphs[index].box))
                continue
            for shape in put.glyphs[index].shapes:
                span = put.flow.spans(symbols.ink([shape], st))
                on = range(glyph.track, glyph.track + glyph.lines)
                crossed = [t for t in on if span[2] <= put.tracks[t].at <= span[3]]
                if len(crossed) == 1:
                    ink.setdefault(crossed[0], []).append(span)
        for run in free_runs(built, page):
            for a, b in pairwise(run.pins):
                first, last = put.tracks[a].at, put.tracks[b].at
                pitches.setdefault((run.tag, run.sheet), set()).add(
                    round((last - first) / (b - a), 3)
                )
                found = [last - end for *_, end in texts.get(a, [])]
                found += [start - first for _, _, start, _ in texts.get(b, [])]
                found += [
                    under[2] - over[3]
                    for tops, bottoms in (
                        (texts.get(a, []), ink.get(b, [])),
                        (ink.get(a, []), texts.get(b, [])),
                    )
                    for over in tops
                    for under in bottoms
                    if over[0] < under[1] and under[0] < over[1]
                ]
                if not found:
                    continue
                least = min(found)
                beside = [
                    names[b, column][0] - end
                    for (track, column), (_, end) in names.items()
                    if track == a and (b, column) in names
                ]
                gaps.setdefault((run.tag, run.sheet), []).append(min([least, *beside]))
                if least < st.line_clear - EPS:
                    out.append(
                        f"the free pins on tracks {a} and {b} of page {page.label} stand too "
                        f"close: {least:.1f} pt between their texts"
                    )
    for (tag, sheet), steps in pitches.items():
        where = f"the free pins of {tag} on sheet {sheet}"
        if len(steps) > 1:
            out.append(f"{where} stand at more than one pitch: {sorted(steps)} pt")
        least = min(gaps.get((tag, sheet), [0.0]))
        if least >= st.line_clear + st.grid - EPS:
            out.append(f"{where} stand too far apart: {least:.1f} pt between their texts")
    return out


def line_faults(placed: Placed) -> list[str]:
    """Return each two lines of *placed* that lie on each other or stand too close, as sentences.

    Two lines that share a stretch read as one wire, and they can be on two points. Two lanes
    that share a track stand at least `Style.lane` apart. The arc of a hop on each then clears
    the other, and so does a slant. `overlaps()` compares texts with ink, and does not see a
    line on a line.

    The cell of each crossing also reaches `Style.hop` or more to both sides along the row. In a
    shorter one, a line closes the arc of the hop and ends on the line that it crosses. The
    check does not look at the slants themselves.
    """
    out: list[str] = []
    along = placed.flow.along
    for at, cell in placed.grid.cells.items():
        if cell.token == "crossing":
            middle = along(*placed.middle(*at))
            reach = min(abs(along(*placed.side(*at, side)) - middle) for side in ("W", "E"))
            if reach < placed.style.hop - EPS:
                out.append(
                    f"the hop of cell {at} on page {placed.grid.label} has {reach:.1f} pt beside it"
                )
    runs: dict[bool, list[tuple[float, float, float, tuple[int, int]]]] = {False: [], True: []}
    for box, _, at in wires(placed):
        a0, a1, c0, c1 = placed.flow.spans(box)
        if c1 - c0 < EPS:
            runs[False].append((c0, a0, a1, at))
        elif a1 - a0 < EPS:
            runs[True].append((a0, c0, c1, at))
    for across, found in runs.items():
        room = placed.style.lane if across else 2 * EPS
        found.sort()
        for i, (place, start, end, at) in enumerate(found):
            for other, first, last, to in found[i + 1 :]:
                if other - place > room - EPS:
                    break
                shared = min(end, last) - max(start, first)
                if shared > EPS:
                    out.append(
                        f"the lines of cells {at} and {to} on page {placed.grid.label} run"
                        f" {other - place:.1f} pt apart for {shared:.1f} pt"
                    )
    return out


def _apart(a: Box, b: Box) -> bool:
    return (
        a.x + a.w <= b.x + EPS
        or b.x + b.w <= a.x + EPS
        or a.y + a.h <= b.y + EPS
        or b.y + b.h <= a.y + EPS
    )


def chevron_faults(pages: Package) -> list[str]:
    """Return each chevron of a molded plug that stands on other ink or on a text, as a sentence.

    A chevron stands at a pin of a glyph's symbol, for each plug of the
    glyph (`Glyph.plugs`). Its box stays clear of
    every text of the page and of the other ink of its symbol: a slash,
    a capsule or a body. The line that it stands on runs through it, so
    a level or upright line does not count. `ferrule.grid.overlaps.overlaps()`
    compares texts with ink, and does not see ink on ink. The check finds
    one chevron for each plug, or it reports the glyph.
    """
    out: list[str] = []
    for page in pages.pages:
        put = page.placed
        st = put.style
        texts = [(text.text, fonts.box(text, st)) for each in put.puts for text in each.texts]
        for index, glyph in enumerate(put.grid.glyphs):
            sym = put.glyphs[index]
            # The point of each chevron is on the line of its pin, within its plugs' reach.
            tips = [
                (pin.x, pin.y, count * st.sizes.chevron_pitch)
                for name, line, count in glyph.plugs
                if (pin := sym.pin(name, line)) is not None
            ]
            if not glyph.plugs:
                continue
            chevrons = [
                shape
                for shape in sym.shapes
                if isinstance(shape, Polyline)
                and len(shape.points) == 3
                and any(
                    min(abs(px - x), abs(py - y)) < EPS
                    and max(abs(px - x), abs(py - y)) <= reach + EPS
                    for x, y, reach in tips
                    for px, py in shape.points[1:2]
                )
            ]
            # A change to how a chevron is drawn must fail here, not turn the check off.
            want = sum(count for _, _, count in glyph.plugs)
            if len(chevrons) != want:
                out.append(
                    f"{glyph.text} on page {page.label} has {want} plugs and"
                    f" {len(chevrons)} chevrons that the check finds"
                )
            others = [
                shape
                for shape in sym.shapes
                if shape not in chevrons
                and not (
                    isinstance(shape, Line)
                    and (abs(shape.x1 - shape.x2) < EPS or abs(shape.y1 - shape.y2) < EPS)
                )
            ]
            for chevron in chevrons:
                box = symbols.ink([chevron], st)
                for other in others:
                    if not _apart(box, symbols.ink([other], st)):
                        out.append(
                            f"a chevron of {glyph.text} on page {page.label} stands on the ink"
                            f" of its symbol: {other}"
                        )
                for text, stands in texts:
                    if not _apart(box, stands):
                        out.append(
                            f"a chevron of {glyph.text} on page {page.label} stands on {text!r}"
                        )
    return out


def _tied(built: BuiltProject) -> dict[NodeId, list[NodeId]]:
    """Return the ends that mounting ties to each end (`BuiltProject.ties`)."""
    tied: defaultdict[NodeId, list[NodeId]] = defaultdict(list)
    for a, b in built.ties:
        tied[a].append(b)
        tied[b].append(a)
    return tied


def core_faults(built: BuiltProject, pages: Package) -> list[str]:
    """Return each fault in the cores of the pre-made cables that *pages* draw, as a sentence.

    A page draws cores and a capsule only for a cable that plugs into a
    strip or another device by a plug that is not molded, such as a
    ZIPLink cable in its module. The flying leads of a cordset draw none.
    Nor does an extension whose molded plug goes into a field box: the page
    draws chevrons at the sensor's pin. A row that draws a pin with such a
    cable needs each core of the pin on a page, and the pin of the strip or
    the device where the cables end.

    The check reads the device that the cables end in, and not
    `drawn_cords`, which the pages are drawn from. The cables end in flying
    leads when that device is the pin's own or is a pre-made cable. The
    last cable's plug is molded when `BuiltCord.plug` says so.
    """
    cables = {d.tag for d in built.devices if d.premade}
    rows = frozenset().union(*(row_pins(built, sheet) for sheet in built.sheets))
    plugged: set[tuple[str, str]] = set()
    molded: set[tuple[str, str]] = set()
    needed: list[tuple[PinId, NodeId, BuiltCords]] = []
    for d in built.devices:
        for name, cords in () if d.premade else d.cords.items():
            lands = cords.lands
            if isinstance(lands, PinId) and lands.tag in {d.tag, *cables}:
                continue
            if cords.cords[-1].plug:
                molded |= {(cord.tag, cord.type) for cord in cords.cords}
                continue
            plugged |= {(cord.tag, cord.type) for cord in cords.cords}
            if (pin := PinId(d.tag, name)) in rows:
                needed.append((pin, lands, cords))
    out: list[str] = []
    cores: set[tuple[str | None, str, NodeId | None]] = set()
    ported: set[NodeId | None] = set()
    for page in pages.pages:
        grid = page.placed.grid
        for cell in grid.cells.values():
            ported |= {port.pin for port in cell.ports}
            glyph = None if cell.glyph is None else grid.glyphs[cell.glyph]
            if glyph is not None and glyph.cable is not None and cell.w is not None:
                cores.add((glyph.device, glyph.cable, cell.w.pin))
        out += [
            f"page {page.label} draws cores of {glyph.device}'s {glyph.cable},"
            f" which plugs {'in by a molded plug' if key in molded else 'into nothing'}"
            for glyph in grid.glyphs
            if glyph.cable is not None and (key := (glyph.device, glyph.cable)) not in plugged
        ]
    for pin, lands, cords in needed:
        out += [
            f"no page draws the core {cord.core} of {cord.tag}'s {cord.type} for {pin}"
            for cord in cords.cords
            if (cord.tag, cord.type, cord.pin) not in cores
        ]
        if lands not in ported:
            out.append(f"no page draws {lands}, where the cables of {pin} end")
    return out


def lead_faults(built: BuiltProject, pages: Package, style: Style = STYLE) -> list[str]:
    """Return each glyph that does not print the leads of its cordset as *style* asks, as a sentence.

    A pin on a connector prints as its color, its pin number, or both,
    such as "4 BK" (`Style.labels.leads`). The color is the one of the lead at
    the end of the sensor's cables, whatever tags these have. A sensor whose
    cables plug into another device prints its own color. The check
    finds the lead by the ties of mounting. A stub prints the pins that it draws
    side by side. A glyph with lines about spare leads (`Glyph.notes`) prints
    the note.
    """
    numbers = {d.tag: d.numbers for d in built.devices if d.numbers}
    cables = {d.tag for d in built.devices if d.premade}
    tied = _tied(built)

    def color(pin: PinId) -> str:
        seen: list[PinId] = [pin]
        while further := [
            end
            for end in tied.get(seen[-1], ())
            if isinstance(end, PinId) and end.tag in cables and end not in seen
        ]:
            seen.append(further[0])
        plugs_in = any(end not in seen for end in tied.get(seen[-1], ()))
        return pin.pin if plugs_in else seen[-1].pin

    def lead(pin: NodeId | None) -> str | None:
        number = numbers.get(pin.tag, {}).get(pin.pin) if isinstance(pin, PinId) else None
        if number is None or not isinstance(pin, PinId):
            return None
        name = color(pin)
        both = number if number == name else f"{number} {name}"
        return {"color": name, "pin": number, "both": both}[style.labels.leads]

    out: list[str] = []
    for page in pages.pages:
        put = page.placed
        prints = {each.entry for each in put.puts if each.texts}
        for index, glyph in enumerate(put.grid.glyphs):
            if glyph.device not in numbers or glyph.kind in NAME_KINDS or glyph.cable is not None:
                continue
            ports = [port for at in cells_of(glyph) for port in put.grid.cells[at].ports]
            want = [lead(port.pin) for port in ports]
            for stub in put.grid.stubs:
                if stub.glyph == index:
                    leads = [lead(port.pin) for port in stub.pins]
                    want.append(", ".join(filter(None, leads)) if all(leads) else None)
            want += glyph.notes
            found = Counter(
                entry.text
                for i, entry in enumerate(put.entries)
                if isinstance(entry.at, AtSlot | AtPort) and entry.at.glyph == index and i in prints
            )
            missing = Counter(text for text in want if text) - found
            if missing:
                out.append(
                    f"{glyph.text} on page {page.label} does not print {sorted(missing)}:"
                    f" it prints {sorted(found)}"
                )
    return out


def spare_faults(pages: Package) -> list[str]:
    """Return each line of a page that runs into the stub of a spare core of a cable, as a sentence.

    A spare core of a cable is a stub from the capsule to its pin "spare".
    No line of a cell may meet it, so the stub reads as
    a core that joins nothing. Whether its "spare" stands on a line,
    `ferrule.grid.overlaps.overlaps()` reports.
    """
    out: list[str] = []
    for page in pages.pages:
        put = page.placed
        lines = wires(put)
        for index, glyph in enumerate(put.grid.glyphs):
            if not glyph.spares:
                continue
            sym = put.glyphs[index]
            for pin in sym.pins:
                if pin.name != "spare":
                    continue
                near, *_ = put.flow.spans(sym.box)
                far, across = put.flow.along(pin.x, pin.y), put.flow.across(pin.x, pin.y)
                for box, _, at in lines:
                    start, stop, first, last = put.flow.spans(box)
                    if (
                        start <= far + EPS
                        and near - EPS <= stop
                        and first - EPS <= across <= last + EPS
                    ):
                        out.append(
                            f"the line of cell {at} on page {page.label} runs into the stub of"
                            f" a spare core of {glyph.device}, on line {pin.line}"
                        )
    return out
