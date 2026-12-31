"""Draw every sheet of a built project as whole pages, from the grid.

`package(built)` returns each page of the project: the placed grid of its
rows, the figures of its block devices, its cross-references and the line
numbers that its border prints. `draw(built, page)` returns the scene of
one page. A sheet with no rows is a page with its border and its figures.

`package()` first gives a figure to each wired device that no row draws, and
adds the sheet "Devices" for each device that no `show=` lists
(`ferrule.grid.boxed`). The steps then read that build:

1. Compose the grid of each sheet (`ferrule.grid.sheet.composed`).
2. Place the figures of each `show=` (`ferrule.figures`).
3. Cut each grid into the pages that fit (`ferrule.grid.cut`). The measure
   places a page with a stand-in for each reference, and it keeps the page
   left of the figures that stand at the right edge of that page.
4. Place each page (`ferrule.grid.place`).
5. Read the place of each part, each arrow and each terminal of a figure
   from the placed pages, and give each reference its text
   (`ferrule.xref`).

The pages say how wide the widest reference is, because it prints the
longest page number. In the first pass, the page numbers are those of the
sheets. `package()` repeats steps 2 and 3 while a page number is wider than
the pass counted. The width only grows from one pass to the next, so the
passes end. A cut can also ask for a sheet that is composed again, with its
rows apart or with an arrow at a pin. A sheet keeps its arrows and stays apart,
and it has a limited number of pins, so that ends too. A reference can
keep room for a page that an earlier pass had and a later pass did
not. That room stays blank.

Where things stand on a page:

- The rows start at the top left corner of `Frame.rows`.
- On a page with rows, the figures stand in a column at the top of the right
  edge of that room. On a sheet with no rows, they fill the pages in columns
  from the left.
- The border, the zone bands, the line numbers and the title band are
  those of `ferrule.frame.border`. A line number prints at each line that
  a reference names.
- The contact list of a coil stands past the last column of the rows, by the
  end of the coil's line (`ferrule.grid.lists`).
- The comments of a page stand past its contact lists, or before its first
  column when `Style.comments` says so. On a level page they are a column of
  texts that start at one x, each level with the first line of its row. On an
  upright page they are one band, each centered under the first line of its
  row, along the foot of the room (`ferrule.grid.comments`).

The tables of the strips in a `show=` (`ferrule.striptable`) and the drawings of its
cables (`ferrule.cablesheet`) come last, in the order of the `show=`, so
they move nothing on the other pages. On a sheet with no rows, they start
right of its last figure. A sheet with rows gets a page of its own
for them, after the pages of its rows.

The pictures and the layouts of a `show=` stand in one row in the middle of a page
(`ferrule.picturerow`). That page comes after all other pages of the sheet. When
the sheet has nothing else to draw, it is the only page. The layouts of a sheet all
have one scale. The page asks each one for text that people can read at that scale.

A reference names the middle of the symbol of a part, the end of the line
at an arrow, and the terminal of a figure. A reference by line names the
first line of a part. Under a coil, the places of a contact follow the
order of the pages, and on one page they run from the top track down and
then from left to right. A click on a reference opens the page that it names.
`draw()` lays the area of the link over the text, as a group with a `href`.

`package()` also returns the findings of the pages: those of the cut, a
`page-mismatch` warning for each sheet that does not match the wires of the
build and a `wire-not-drawn` info for each sheet that leaves out a wire
that ferrule does not draw yet, and for the wires that no sheet asks for
and no page draws (`ferrule.grid.mismatch`), a
`page-crowded` warning for each place where the placement found a text
or a symbol with no room of its own and for each figure that does not fit
on its page, one for each strip and each cable of a `show=` that is too wide for a page, an `earth-not-drawn` warning for
each earth `.pin()` of a device whose symbols have no earth pin and for
each ground wire on a pin of a supply that no row and no figure draws, a `show-item`
warning for each device in a `show=` that has no figure on the sheet, a
`comment-not-drawn` warning for each comment on a row that no page draws, an
`interlock-not-drawn` info for each two devices of a mechanical interlock that
no page draws a mark between, a
`look-principle` warning for each principle of the look that a size of
the style breaks (`ferrule.principles`), a `title-crowded` warning for
each page whose title band has a text wider than its cell. The pages
still draw.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import combinations
from typing import TYPE_CHECKING

from ferrule import cableends, cablesheet, figures, fonts, principles, striptable, symbols, xref
from ferrule.built import (
    BuiltBankRef,
    BuiltCable,
    BuiltEnd,
    BuiltPartRef,
    BuiltPin,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRow,
    BuiltStrip,
    bonded_outputs,
    margin_note,
    part_refs,
    source_pins,
)
from ferrule.coils import Moved
from ferrule.ends import Ends, other_end
from ferrule.figures import FigurePlace
from ferrule.findings import Finding, Where, finding
from ferrule.frame import Frame, border, page_note, page_title, title_cells, title_overflow
from ferrule.grid.boxed import boxed
from ferrule.grid.cells import CUT_KINDS, NAME_KINDS, Glyph, Grid, cells_of, parts_of
from ferrule.grid.cut import Cut, cut
from ferrule.grid.draw import draw as draw_rows
from ferrule.grid.joined import rows_joined
from ferrule.grid.layers import AtList, AtPort, Entry, marked
from ferrule.grid.mismatch import mismatches, off_sheets, row_hint, undrawn_ends
from ferrule.grid.place import pitched, place, reworded
from ferrule.grid.placed import Placed, inks
from ferrule.grid.refs import (
    PART_KINDS,
    Cite,
    Room,
    arrow_ends,
    contacts_of,
    entries,
    figured_pins,
    line_ends,
    refs_at,
    room,
)
from ferrule.grid.sheet import composed, edges, measure
from ferrule.grid.symbol import stubs
from ferrule.grid.uses import Crossed, Uses
from ferrule.ids import BankId, CoreId, NodeId, PinId, RailId, TerminalId, tag_of
from ferrule.layouts import Layout
from ferrule.picturerow import in_row
from ferrule.rows import CLEAR
from ferrule.scene import Box, Group, Image, Item, Scene, Text
from ferrule.shown import Shown, laid, whole_room
from ferrule.style import STYLE, Style

if TYPE_CHECKING:
    from ferrule.pictures import Picture

LAYOUT_TEXT = 11.0
"""The size that the tags of a panel layout print at when it has room for them, in points.

Drafting standards ask for letters of 2.5 to 3 mm, which are texts of about 10 to 12 points.
"""


@dataclass(frozen=True)
class Page:
    """One page of a package.

    `number` is the number of the page's sheet. `where` is the line of the
    sheet, or line 0 for the sheet "Devices" that ferrule adds. `placed` holds the rows,
    with every reference. `figures` holds the figures of the page's block
    devices, each with its zones. `lines` holds the number of each line
    of the page that a reference names (`xref.line_of`). `cited` holds the
    number of the page that each reference of the package names, by the
    text of the reference, such as "4.1" for "(4.1-06)". `tables` holds the
    tables of strips that the page draws. `pictures` holds the picture files
    and the layouts that it draws. `note` says that
    the page may be wrong, when the build or the drawing of the package
    has an error.
    """

    number: int
    where: Where
    placed: Placed
    figures: tuple[FigurePlace, ...] = ()
    lines: frozenset[int] = frozenset()
    cited: Mapping[str, str] = field(default_factory=dict)
    tables: tuple[Group, ...] = ()
    pictures: tuple[Image, ...] = ()
    note: str = ""

    @property
    def label(self) -> str:
        """The number of the page as it prints, such as "4.1"."""
        return self.placed.grid.label

    @property
    def continued(self) -> bool:
        """Whether the page goes on from another page of its sheet."""
        return self.placed.grid.piece != (0, 0)

    @property
    def title(self) -> str:
        """The title that the page prints, such as "Motors (continued)", or "" for a sheet with none."""
        return page_title(self.placed.grid.title, self.continued)


@dataclass(frozen=True)
class Package:
    """Every page of a project that has rows or figures, in order, and the findings of the pages.

    The cover is not one of them (`ferrule.cover`).
    """

    pages: tuple[Page, ...]
    findings: tuple[Finding, ...] = ()

    def page(self, label: str) -> Page:
        """Return the page that prints the number *label*, or raise `KeyError`."""
        for page in self.pages:
            if page.label == label:
                return page
        raise KeyError(label)


def package(built: BuiltProject, style: Style = STYLE) -> Package:
    """Return every page of *built*, with its rows, its figures and its references.

    `Style.circuits` says which way the lines of the rows run on every page.
    Each sheet is composed with no pages, and the cut makes its
    pages. Each page draws the spans that it holds, split where a page
    ends. When a cut would go through joined rows, or a row fits on no
    page, the sheet is composed again with its rows apart (`_parted`).
    When a cut parts a pin from a text that stands for it, the sheet is
    composed again with an arrow at the pin, which the text cites (`_crossed`).
    The arrow stays when a later cut brings the text back to the page of the
    pin. The two then refer to each other on that page. Without the arrow, the
    sheet could go back to the cut that asked for it, and the passes would not end.
    The sheets are cut again while a page number gets wider.
    """
    built, goes, printed = boxed(built)
    grids = {sheet.number: composed(built, sheet, style) for sheet in built.sheets}
    labels = {str(number) for number in grids}
    ends = Uses(built).ends
    while True:
        held = room(built, list(grids.values()), labels, style)
        # No page has a smaller pitch than the whole sheet.
        spaced = {
            number: pitched(grid, entries(grid, built, held, style)[0], style)
            for number, grid in grids.items()
        }
        whole = figures.whole(built, _named(built, grids.values()), goes, held.widest, style)
        # The figures of each page of a sheet. A sheet with rows has them on its first page.
        shown: dict[int, list[tuple[FigurePlace, ...]]] = {}
        for sheet in built.sheets:
            listed = [whole[tag] for tag in sheet.show if tag in whole]
            shown[sheet.number] = (
                [figures.beside(listed, style)]
                if sheet.blocks
                else figures.in_columns(listed, style)
            )
        # The width that the figures of a page take from its rows, by the number of the page.
        taken = {
            str(sheet.number): figures.width(shown[sheet.number][0], style)
            for sheet in built.sheets
            if sheet.blocks
        }
        over = measure(built, style, held, taken)
        cuts = {
            sheet.number: cut(spaced[sheet.number], built, over)
            if sheet.blocks
            else Cut(tuple(_nth(spaced[sheet.number], n) for n in range(len(shown[sheet.number]))))
            for sheet in built.sheets
        }
        # Each time, a sheet gets its rows apart or an arrow at one more pin or name, and it
        # keeps both. So this ends.
        if again := _composed_again(built, grids, cuts, ends, style):
            grids |= again
            continue
        longer = labels | {grid.label for found in cuts.values() for grid in found.pages}
        if xref.widest(longer, style) <= xref.widest(labels, style) + 1e-9:
            break
        labels = longer
    where = {sheet.number: Where(sheet.file, sheet.line) for sheet in built.sheets}
    pages = tuple(
        Page(
            number,
            where[number],
            place(
                grid,
                entries(grid, built, held, style)[0],
                style,
                Frame(style).room(taken.get(grid.label, 0.0)),
            ),
            # A cut can make more pages than have figures.
            shown[number][n] if n < len(shown[number]) else (),
        )
        for number, found in cuts.items()
        for n, grid in enumerate(found.pages)
    )
    for page in pages:
        # A jumper on the stub of a pin of another point is a bug in ferrule, so this raises.
        figures.board(page.figures, style)
    pages = _refer(built, pages, held, style)
    findings = [f for found in cuts.values() for f in found.findings]
    undrawn = undrawn_ends(
        built,
        [page.placed.grid for page in pages],
        {figure.device for page in pages for figure in page.figures},
        printed,
    )
    for sheet in built.sheets:
        if sheet.blocks:
            final = [page.placed.grid for page in pages if page.number == sheet.number]
            findings += mismatches(built, sheet, final, undrawn, style.draw_spares)
    findings += _crowded(built, pages)
    earths = _earths(built, list(grids.values()), style)
    findings += [warning for _, warning in earths]
    findings += off_sheets(built, undrawn, {(tag, warning.where) for tag, warning in earths})
    findings += _shown_left(built, pages)
    findings += _notes_left(built, pages)
    findings += _comments_left(built, grids)
    findings += _marks_left(built, pages)
    findings += _interlocks_left(built, pages)
    findings += _principles(built, style)
    pages, wide = _tables(built, pages, style)
    findings += wide
    pages = _pictured(built, pages, style)
    findings += _titles(built, pages, style)
    note = margin_note(built, [*built.findings, *findings])
    return Package(tuple(replace(page, note=note) for page in pages), tuple(findings))


def _nth(grid: Grid, n: int) -> Grid:
    """Return *grid*, the grid of a sheet or its first page, as page *n* of the sheet. Page 0 is the first."""
    number = grid.label.partition(".")[0]
    return replace(grid, label=f"{number}.{n}" if n else number, piece=(n, 0))


def _composed_again(
    built: BuiltProject,
    grids: Mapping[int, Grid],
    cuts: Mapping[int, Cut],
    ends: Mapping[BuiltPointRef, tuple[NodeId, ...]],
    style: Style,
) -> dict[int, Grid]:
    """Return a grid for each sheet that *cuts* show has to be composed again, by its number.

    A sheet with joined rows that a cut goes through gets its rows apart
    (`_parted`). When there is none, each sheet gets an arrow at each pin and name that
    its cut parts from a text (`_crossed`). *ends* is `Uses.ends`.
    """
    parted = _parted(built, grids, cuts)
    crossed = {n: grids[n].crossed for n in cuts}
    if not parted:
        crossed = {n: crossed[n] | _crossed(ends, found.pages) for n, found in cuts.items()}
    return {
        n: composed(built, sheet, style, apart=n in parted or grids[n].apart, crossed=crossed[n])
        for sheet in built.sheets
        if (n := sheet.number) in parted or crossed[n] != grids[n].crossed
    }


def _parted(
    built: BuiltProject, grids: Mapping[int, Grid], cuts: Mapping[int, Cut]
) -> frozenset[int]:
    """Return the sheets of *cuts* with joined rows (`ferrule.grid.joined`) that have to stand apart.

    Joined rows are one row. A cut between two columns goes through it, and
    a sheet with an error has a row or a block that is too long for a page.
    """
    return frozenset(
        number
        for number, found in cuts.items()
        if (found.columns or any(f.level == "error" for f in found.findings))
        and not grids[number].apart
        and rows_joined(built, number) is not built
    )


def _one_arrow(grid: Grid, one: int, other: int) -> bool:
    """Say whether glyphs *one* and *other* of *grid* are the two ends of an arrow that belongs to a row (`RowArrow`)."""
    tracks = {grid.glyphs[one].track, grid.glyphs[other].track}
    return any(
        each.kind == "branch" and tracks <= {*range(each.track, each.stop)} for each in grid.ranges
    )


def _crossed(ends: Mapping[BuiltPointRef, tuple[NodeId, ...]], pages: Sequence[Grid]) -> Crossed:
    """Return each pin that a row draws on one of *pages*, and that only a name stands for on another.

    *pages* are the pages of one sheet, and *ends* holds the pins at the end
    of the row of each `as` name (`Uses.ends`). The name of a pin can be a text, the
    symbol that a block starts at or the end of a stub. Any name of a
    terminal but an `as` name, such as "TB-1 / P", has no reference, so it
    doesn't count.

    The value also holds each `as` name that a line starts at on a page where
    the end of its row doesn't print the name. A name that ends at a rail
    doesn't count, because each page names its rails.

    The names that the cut itself puts at a line don't count. Each one prints
    the number of its wire, which can be the text of an `as` name too. It stands
    for no pin, and the two sides of the cut refer to each other.
    """
    if len(pages) < 2:
        return frozenset()
    drawn: dict[NodeId, set[str]] = {}
    named: dict[NodeId, set[str]] = {}
    # The pages with the text of each `as` name at the end of its row, and those where a line
    # starts at the name.
    homes: dict[BuiltPointRef, set[str]] = {}
    starts: dict[BuiltPointRef, set[str]] = {}
    for page in pages:
        texts: list[NodeId] = [pin for stub in page.stubs for pin in stub.to.names]
        for glyph in page.glyphs:
            cells = [page.cells[at] for at in cells_of(glyph) if at in page.cells]
            ports = [port for cell in cells for port in cell.ports]
            pins = [port.pin for port in ports if port.pin is not None]
            if glyph.kind in ("part", "end", "terminal"):
                for pin in pins:
                    drawn.setdefault(pin, set()).add(page.label)
            elif glyph.kind == "source":
                texts += pins
            elif glyph.kind in NAME_KINDS - CUT_KINDS:
                texts += [name for port in ports for name in port.names]
                texts += [glyph.output] if glyph.output is not None else []
                sides = {side for cell in cells for side in cell.sides}
                points = {port.point for port in ports}
                for name in ends:
                    if name.name == glyph.text and not points.isdisjoint(name.points):
                        # A row ends at the name when its line runs into the name.
                        on = homes if sides and sides <= {"W", "N"} else starts
                        on.setdefault(name, set()).add(page.label)
        for pin in texts:
            if isinstance(pin, PinId):
                named.setdefault(pin, set()).add(page.label)
    apart: set[NodeId | BuiltPointRef] = {
        pin for pin in drawn.keys() & named.keys() if named[pin] - drawn[pin]
    }
    for name, on in starts.items():
        # A row that goes on past its name may print no text of it. Its last pins then count.
        near = homes.get(name) or set().union(*(drawn.get(pin, on) for pin in ends[name]))
        if on - near and not any(isinstance(pin, RailId) for pin in ends[name]):
            apart.add(name)
    return frozenset(apart)


def draw(built: BuiltProject, page: Page) -> Scene:
    """Return the scene of *page* in the style that it was placed with: its border, its rows and its figures.

    The note of the page stands in the margin above the border.
    """
    grid, style = page.placed.grid, page.placed.style
    frame = Frame(style)
    # No reference names a line of a page that has only tables or pictures, so it prints no line numbers.
    span = None if (page.tables or page.pictures) and not page.figures else frame.span
    edge = border(
        built.project,
        grid.title,
        grid.label,
        page.continued,
        page.lines,
        span,
        style,
        built.title_block,
        built.draft,
    )
    items: list[Item] = [Group(("border",), tuple(edge))]
    items += draw_rows(page.placed, built).items
    items += [figures.draw(figure, style) for figure in page.figures]
    items += page.tables
    items += _links(page)
    items += page_note(page.note, style)
    return Scene(
        style.page_width,
        style.page_height,
        tuple(items),
        fit_dashes=True,
        page=page.label,
        pictures=page.pictures,
    )


def _links(page: Page) -> list[Group]:
    """Return the area of a link over each reference of *page*, to the page that the reference names.

    The references are on the rows, at the terminals of the figures and in the
    tables. "(not drawn)" names no page.
    """
    placed, style = page.placed, page.placed.style
    texts = [
        text
        for put in placed.puts
        if placed.entries[put.entry].layer == "references"
        for text in put.texts
    ]
    for figure in page.figures:
        zones = [terminal.zone for terminal in figure.terminals]
        texts += [Text(t.x, t.y, t.text, t.role, t.anchor) for t in zones if t is not None]
    texts += [
        text
        for table in page.tables
        for text in table.items
        if isinstance(text, Text) and text.role == "xref"
    ]
    return [
        Group(("reference",), (), box=fonts.piece_box(text, *each.span(), style), href=label)
        for text in texts
        for each in re.finditer(r"\([^() ]+\)", text.text)
        if (label := page.cited.get(each[0])) is not None
    ]


def _named(built: BuiltProject, grids: Iterable[Grid]) -> set[NodeId]:
    """Return each pin that a row of *grids* draws, and each pin of a block that a text at the end of a line stands for."""
    figured = figured_pins(built)
    found: set[NodeId] = set()
    for grid in grids:
        for glyph in grid.glyphs:
            if glyph.kind not in NAME_KINDS:
                ports = [port for at in cells_of(glyph) for port in grid.cells[at].ports]
                found |= {port.pin for port in ports if port.pin is not None}
        found |= {pin for each in line_ends(grid, figured) for pin in each.figured}
    return found


def _in_order(grid: Grid) -> Iterator[tuple[int, Glyph]]:
    """Yield each glyph of *grid* with its index, from the top track down and then from left to right."""
    order = sorted(
        range(len(grid.glyphs)), key=lambda i: (grid.glyphs[i].track, grid.glyphs[i].column, i)
    )
    for index in order:
        yield index, grid.glyphs[index]


def _line_end(put: Placed, index: int, stub: int | None) -> xref.Spot:
    """Return the place that a reference to a text names.

    The text is the one of glyph *index*, or the one at the end of stub *stub* under it. The
    place is where the first line of the glyph ends, or where the stub leaves
    the glyph. A reference by line to a stub then names the row of the glyph.
    """
    glyph = put.grid.glyphs[index]
    pin = put.glyphs[index].pins[0]
    if stub is None:
        return xref.Spot(put.grid.label, pin.x, pin.y)
    port = AtPort(index, put.grid.stubs[stub].name)
    row = put.middle(glyph.track, glyph.column)[1]
    return xref.Spot(put.grid.label, *put.at(port), row)


def _refer(
    built: BuiltProject, pages: tuple[Page, ...], held: Room, style: Style
) -> tuple[Page, ...]:
    """Return *pages* with the text of each reference, and the figures with their zones."""
    devices = figures.blocks(built)
    # Where the pages draw each part, each pin of a block, each text that stands for such a pin
    # and each arrow, and where a figure draws each pin.
    parts: dict[xref.Key, list[tuple[xref.Spot, bool]]] = {}
    rows: dict[tuple[str, str], list[xref.Spot]] = {}
    names: dict[tuple[str, str], list[xref.Spot]] = {}
    ends: list[tuple[Grid, int, xref.End]] = []
    contacts: dict[Moved, list[xref.Spot]] = {}
    # The first symbol of each device, and the first one that has an earth pin.
    firsts: dict[str, xref.Spot] = {}
    earthed: dict[str, xref.Spot] = {}
    # The place of each pin on each figure that draws it, by the number of the page and in the
    # order of the pages.
    on_figure: dict[tuple[str, str], dict[str, xref.Spot]] = {}
    for page in pages:
        put, grid, label = page.placed, page.placed.grid, page.label
        for index, glyph in _in_order(grid):
            box = put.glyphs[index].box
            cx, cy = box.x + box.w / 2, box.y + box.h / 2
            if glyph.kind in PART_KINDS and glyph.device is not None:
                spots: dict[int, xref.Spot] = {}
                for line, part in parts_of(glyph):
                    if part is None:
                        continue
                    # A reference by line names the part's first line, because the middle of
                    # its box need not be on a line. A part of a span is at its own line.
                    mx, my = put.middle(glyph.track + line, glyph.column)
                    at = (mx, my) if glyph.parts else (cx, cy)
                    # A reference by line names the line of the part, at y = `my`.
                    spots[line] = xref.Spot(label, *at, my)
                    parts.setdefault((glyph.device, part), []).append((spots[line], glyph.nc))
                for contact, line in contacts_of(grid, glyph, held.coils).items():
                    contacts.setdefault(contact, []).append(spots[line])
                for spot in spots.values():
                    firsts.setdefault(glyph.device, spot)
                    if "earth" in glyph.stubs:
                        earthed.setdefault(glyph.device, spot)
            if glyph.kind not in NAME_KINDS:
                for track, column in cells_of(glyph):
                    # The middle of the box along the lines, at the line of the pin.
                    mx, my = put.middle(track, column)
                    spot = xref.Spot(
                        label, *put.flow.xy(put.flow.along(cx, cy), put.flow.across(mx, my))
                    )
                    for port in grid.cells[track, column].ports:
                        if port.pin is not None and (key := figures.block_pin(devices, port.pin)):
                            rows.setdefault(key, []).append(spot)
        order = {index: k for k, (index, _) in enumerate(_in_order(grid))}
        for index, stub, found in sorted(arrow_ends(grid), key=lambda each: order[each[0]]):
            ends.append((grid, index, replace(found, spot=_line_end(put, index, stub))))
        for each in sorted(line_ends(grid, held.figured), key=lambda each: order[each.glyph]):
            for pin in each.figured:
                spot = _line_end(put, each.glyph, each.stub)
                names.setdefault((pin.tag, pin.pin), []).append(spot)
        for figure in page.figures:
            for terminal in figure.terminals:
                key = (figure.device, terminal.pin)
                on_figure.setdefault(key, {})[label] = figures.spot(label, terminal)
    # Each place that a reference names. The border numbers the lines of these places.
    seen: set[xref.Spot] = set()

    def terminal_of(label: str, key: tuple[str, str]) -> str:
        """Return the reference to the terminal of *key* on a figure of page *label*, or else on the first figure."""
        spots = on_figure[key]
        return xref.cite(spots.get(label) or next(iter(spots.values())), style, seen)

    def matching(grid: Grid, index: int, end: xref.End) -> list[tuple[Grid, int, xref.End]]:
        """Return the ends that match *end* of glyph *index* of *grid*, without the one at the other end of its line."""
        return [
            (page, k, other)
            for page, k, other in ends
            if xref.matches(end, other) and not (page is grid and _one_arrow(grid, index, k))
        ]

    def others(grid: Grid, index: int, end: xref.End) -> list[xref.End]:
        """Return the ends that the text of glyph *index* of *grid* cites, which is *end*.

        A reader sees the ends on this page, so no text cites them. But when an
        arrow has no text on another page, it and the texts on its page cite each
        other.
        """
        found = matching(grid, index, end)
        if end.side == "to":
            away = [other for page, _, other in found if page is not grid]
            return away or [other for *_, other in found]
        return [
            other
            for page, k, other in found
            if page is not grid or all(on is grid for on, *_ in matching(grid, k, other))
        ]

    def text(
        put: Placed, held_for: Entry, cite: Cite, under: dict[int, tuple[xref.XRef, ...]]
    ) -> Entry | None:
        """Return the entry that *cite* stands for on *put*, or None for an entry that prints nothing.

        *held_for* is the entry that made room for it.
        """
        grid = put.grid
        glyph = grid.glyphs[cite.glyph]
        at = cite.at
        match cite.kind:
            case "part":
                assert glyph.device is not None and glyph.part is not None
                if cite.glyph not in under:
                    key = (glyph.device, glyph.part)
                    under[cite.glyph] = held.moves.refs(key, parts, held.named, style, seen)
                lines = under[cite.glyph]
                if cite.line >= len(lines):
                    return None
                ref = lines[cite.line]
                return Entry("references", at, ref.text, mark=ref.contact)
            case "arrow":
                own = next(e for i, k, e in arrow_ends(grid) if (i, k) == (cite.glyph, cite.stub))
                named = 1 if own.pair is not None else xref.expected(own, held.ends)
                right = others(grid, cite.glyph, own)
                named -= xref.expected(own, [end for *_, end in ends]) - len(right)
                said = xref.arrow_text(own, right, named, style, seen)
                return None if said is None else Entry("references", at, said)
            case "terminal":
                keys = [(pin.tag, pin.pin) for pin in cite.pins]
                said = [terminal_of(grid.label, key) for key in keys if key in on_figure]
                if not said:
                    return None
                return replace(refs_at(at, " ".join(dict.fromkeys(said))), mark=held_for.mark)
            case "pin":
                tag = glyph.device or ""
                spot = earthed.get(tag) or firsts.get(tag)
                if spot is None:
                    return None
                return Entry("references", at, xref.cite(spot, style, seen))
            case "contact":
                contact = cite.contact
                assert contact is not None
                places = contacts.get(contact, ())
                said = " ".join(xref.cite(spot, style, seen) for spot in places)
                if not places and not contact.free:
                    said = xref.NOT_DRAWN
                return Entry("references", AtList(cite.glyph, cite.line), said, contact=contact)

    referred: list[Page] = []
    for page in pages:
        put = page.placed
        cites = entries(put.grid, built, held, style)[1]
        under: dict[int, tuple[xref.XRef, ...]] = {}
        new: dict[int, Entry] = {}
        for index in sorted(cites):
            cite = cites[index]
            entry = text(put, put.entries[index], cite, under)
            new[index] = replace(put.entries[index], text="") if entry is None else entry
        for glyph, lines in under.items():
            count = sum(1 for cite in cites.values() if (cite.glyph, cite.kind) == (glyph, "part"))
            if len(lines) > count:
                name = put.grid.glyphs[glyph].text
                raise AssertionError(f"{name} prints {len(lines)} references in room for {count}")
        referred.append(replace(page, placed=reworded(put, new)))

    def row_of(label: str, key: tuple[str, str]) -> str:
        """Return the zone of the row that the terminal of *key* on page *label* names.

        That is the first row on the page that draws the pin, or else the
        first row in the order of the package. For a pin that no row draws,
        it is the first text at the end of a line that stands for the pin,
        chosen in the same way.
        """
        places = rows.get(key) or names.get(key)
        if not places:
            return xref.NOT_DRAWN
        own = next((spot for spot in places if spot.sheet == label), places[0])
        return xref.cite(own, style, seen)

    def zoned(label: str, figure: FigurePlace) -> FigurePlace:
        """Return *figure*, on page *label*, with the text of each zone."""
        terminals = tuple(
            replace(t, zone=replace(t.zone, text=row_of(label, (figure.device, t.pin))))
            if t.zone is not None
            else t
            for t in figure.terminals
        )
        return replace(figure, terminals=terminals)

    referred = [
        replace(page, figures=tuple(zoned(page.label, figure) for figure in page.figures))
        for page in referred
    ]
    # A reference can name a place on a page before or after its own, so the lines of
    # each page are known only when every page has its references.
    lines: dict[str, set[int]] = {}
    for spot in seen:
        lines.setdefault(spot.sheet, set()).add(xref.line_of(spot, style))
    cited = {xref.cite(spot, style): spot.sheet for spot in seen}
    return tuple(
        replace(page, lines=frozenset(lines.get(page.label, ())), cited=cited) for page in referred
    )


def _tables(
    built: BuiltProject, pages: tuple[Page, ...], style: Style
) -> tuple[tuple[Page, ...], list[Finding]]:
    """Return *pages* with a table of each strip and a drawing of each cable that a `show=` lists.

    One that is too wide for a page gets a warning.
    The references of the tables add line numbers to the borders of the
    pages that they name. Nothing else on those pages changes.
    """
    # A strip and a cable with one tag are a finding. The sheet then draws the strip.
    known: dict[str, BuiltStrip | BuiltCable] = {
        each.tag: each for each in (*built.cables, *built.strips)
    }
    shown = {
        s.number: [known[t] for t in dict.fromkeys(s.show) if t in known] for s in built.sheets
    }
    if not any(shown.values()):
        return pages, []
    ends = Ends(built)
    # The border numbers each line that a reference names. So a bank that has no row of its own in
    # a table gets no reference, although its name stands at the head of a rail.
    every = [each for found in shown.values() for each in found]
    rowed = {
        node
        for each in every
        if isinstance(each, BuiltStrip)
        for node in striptable.rowed(each, ends)
    }
    # Each core with a wire has a row in the drawing of its cable.
    cables = {each.tag for each in every if isinstance(each, BuiltCable)}
    seen: set[xref.Spot] = set()
    drawn: dict[NodeId, str] = {
        node: " ".join(dict.fromkeys(xref.cite(spot, style, seen) for spot in spots))
        for node, spots in _terminal_spots(pages, ends).items()
        if node in rowed or (isinstance(node, CoreId) and ends.end(node).tag in cables)
    }
    for node in {end for wire in built.wires for end in (wire.start, wire.end)}:
        if isinstance(node, TerminalId | BankId | CoreId):
            drawn.setdefault(node, xref.NOT_DRAWN)
    cited = {xref.cite(spot, style): spot.sheet for spot in seen}
    lines: dict[str, set[int]] = {}
    for spot in seen:
        lines.setdefault(spot.sheet, set()).add(xref.line_of(spot, style))

    room = whole_room(style)

    def right_of(page: Page) -> Box:
        """Return the room for tables on *page*, right of its figures."""
        if not page.figures:
            return room
        x = max(each.ink.x + each.ink.w for each in page.figures) + (CLEAR + 2) * style.grid
        return replace(room, x=x, w=room.x + room.w - x)

    at = cableends.cable_ends(ends)

    def items(listed: list[BuiltStrip | BuiltCable]) -> list[striptable.Table | cablesheet.Drawn]:
        """Return what a sheet draws for each of *listed*. The cables are in line when that fits on a page."""
        wide = room.w
        cables = {
            each.tag: cablesheet.cable(each, ends, at, drawn, style)
            for each in listed
            if isinstance(each, BuiltCable)
        }
        fit = [each for each in cables.values() if each.width <= wide]
        lined = cablesheet.aligned(fit)
        if all(each.width <= wide for each in lined):
            cables |= {each.cable.tag: each for each in lined}
        return [
            striptable.table(each, ends, drawn, wide, style)
            if isinstance(each, BuiltStrip)
            else cables[each.tag]
            for each in listed
        ]

    out: list[Page] = []
    findings: list[Finding] = []
    for sheet in built.sheets:
        own = [
            replace(page, lines=page.lines | lines.get(page.label, set()))
            for page in pages
            if page.number == sheet.number
        ]
        out += own
        if not shown[sheet.number]:
            continue
        tables: list[Shown] = []
        listed = shown[sheet.number]
        for each, table in zip(listed, items(listed), strict=True):
            if table.width > room.w:
                if isinstance(table, striptable.Table):
                    what, table = "table", striptable.too_wide(table)
                    how = "give the strip fewer levels or shorter names"
                else:
                    what, table = "drawing", cablesheet.too_wide(table)
                    how = "give the ends of the cable shorter names"
                findings.append(
                    finding(
                        "page-crowded",
                        Where(sheet.file, sheet.line),
                        problem=f"the {what} of {each.tag} is too wide for the sheet",
                        hint=f"{edges(style)[0].hint(how)}. The page prints only the name",
                        level="warning",
                    )
                )
            tables.append(table)
        empty = _empty(own[0], style)
        first, before = (empty, len(own)) if sheet.blocks else (out.pop(), len(own) - 1)
        for k, placed in enumerate(laid(tables, right_of(first), room, style)):
            page = empty if k else first
            put = replace(page.placed, grid=_nth(page.placed.grid, before + k))
            out.append(
                replace(page, placed=put, tables=tuple(placed), cited={**page.cited, **cited})
            )
    return tuple(out), findings


def _empty(page: Page, style: Style) -> Page:
    """Return a page of the sheet of *page* that draws only its border."""
    # A grid with no cells, so the page can draw nothing of the rows.
    grid = Grid(str(page.number), page.placed.grid.title, (), 0, {}, (), 0, 0)
    return Page(page.number, page.where, place(grid, (), style))


def _pictured(built: BuiltProject, pages: tuple[Page, ...], style: Style) -> tuple[Page, ...]:
    """Return *pages* with the pictures of each `show=`, on the last page of their sheet."""
    out: list[Page] = []
    for sheet in built.sheets:
        own = [page for page in pages if page.number == sheet.number]
        if sheet.pictures:
            if sheet.blocks or own[0].figures or own[0].tables:
                last = _empty(own[0], style)
                grid = _nth(last.placed.grid, len(own))
                own.append(replace(last, placed=replace(last.placed, grid=grid)))
            own[-1] = replace(own[-1], pictures=_readable(sheet.pictures, style))
        out += own
    return tuple(out)


def _readable(pictures: Sequence[Picture | Layout], style: Style) -> tuple[Image, ...]:
    """Return *pictures* in one row, with text of `LAYOUT_TEXT` on the layouts that have room for it.

    The text of a layout shrinks with its drawing. Larger text also takes room
    from a panel, which then prints smaller. So the larger text stays only when
    the text gains more than the panel loses. The smallest text of the row
    decides, because it is the hardest to read. A layout with larger text can
    print a little smaller, and so can one whose tool says no size of text.
    """
    images = _in_row(pictures, style)
    if not (now := _scale_and_text(images)):
        return images
    scale, text = now
    if text * scale >= LAYOUT_TEXT:
        return images
    size = LAYOUT_TEXT / scale
    asked = [each.with_text(size) if isinstance(each, Layout) else each for each in pictures]
    larger = _in_row(asked, style)
    if not (then := _scale_and_text(larger)):
        return images
    text_gains, panel_loses = then[0] * then[1] / (scale * text), scale / then[0]
    return larger if text_gains > panel_loses else images


def _scale_and_text(images: Sequence[Image]) -> tuple[float, float] | None:
    """Return the scale of the layouts of a row in points per mm, and their smallest `Layout.text`.

    Return None when none of them can have larger text. All layouts of a row have one scale.
    """
    found = [
        (image.w / image.picture.width, image.picture.text)
        for image in images
        if isinstance(image.picture, Layout) and image.picture.text
    ]
    return min(found, key=lambda each: each[1]) if found else None


def _in_row(pictures: Sequence[Picture | Layout], style: Style) -> tuple[Image, ...]:
    """Return the place of each of *pictures*, in one row in the middle of an empty page."""
    layouts = [each.largest[1] for each in pictures if isinstance(each, Layout)]
    # In one row, all layouts reach their full size at the height of the highest one.
    boxes = in_row(
        [
            (*each.largest, max(layouts) if isinstance(each, Layout) else each.largest[1])
            for each in pictures
        ],
        whole_room(style),
        CLEAR * style.grid,
    )
    return tuple(
        Image(box.x, box.y, box.w, box.h, picture)
        for box, picture in zip(boxes, pictures, strict=True)
    )


def _terminal_spots(pages: tuple[Page, ...], ends: Ends) -> dict[NodeId, list[xref.Spot]]:
    """Return the places where *pages* draw each terminal and each core, in the order of the pages.

    They are the symbols of the terminal or the core, and the names at the end of a
    line that stand for it, such as the head of the rail of
    `power(TB1[1])`. The name of a rail that comes from another page of its
    sheet stands for no terminal, so it is not one of them. When a terminal
    has no such place, they are the terminals of the figures whose wires
    end at it.
    """
    inked: dict[NodeId, list[xref.Spot]] = {}
    figured: dict[NodeId, list[xref.Spot]] = {}
    for page in pages:
        put, grid = page.placed, page.placed.grid
        for index, glyph in _in_order(grid):
            for track, column in cells_of(glyph):
                for port in grid.cells[track, column].ports:
                    if port.pin is not None and glyph.kind not in NAME_KINDS:
                        spot = xref.Spot(grid.label, *put.middle(track, column))
                        inked.setdefault(port.pin, []).append(spot)
                    for name in port.names:
                        inked.setdefault(name, []).append(_line_end(put, index, None))
        for k, stub in enumerate(grid.stubs):
            for name in stub.to.names:
                inked.setdefault(name, []).append(_line_end(put, stub.glyph, k))
        for figure in page.figures:
            for terminal in figure.terminals:
                pin = PinId(figure.device, terminal.pin)
                for wire in ends.wires_at(pin):
                    spot = figures.spot(grid.label, terminal)
                    figured.setdefault(other_end(wire, pin), []).append(spot)
    found = figured | inked
    return {
        node: at for node, at in found.items() if isinstance(node, TerminalId | BankId | CoreId)
    }


_FEWER = "move some of the rows, or of the devices in `show=`, to another sheet"


def _crowded(built: BuiltProject, pages: tuple[Page, ...]) -> list[Finding]:
    """Return a warning for each place on *pages* where a text or a symbol has no room of its own.

    The warning points at the row, the block or the end whose tracks hold
    the place. For a place in the figure of a block device, or beside the
    names and arrows that a page cut adds, it points at the sheet. On the sheet
    "Devices", which no line of the file declares, it points at the device.
    Figures that don't fit on the page have a warning too (`_unfit`).
    """
    declared = {device.tag: device.declared_at for device in built.devices}
    usual = "give the text room, such as with a shorter description or a row of its own"
    found: list[Finding] = []
    for page in pages:
        grid = page.placed.grid
        places: list[tuple[Where, str, str]] = []

        def at(tag: str, page: Page = page) -> Where:
            return page.where if page.where.line else declared.get(tag) or page.where

        for problem in page.placed.problems:
            if problem.kind != "crowded":
                continue
            ranges = [s for s in grid.ranges if s.track <= problem.track < s.stop]
            inner = max(ranges, key=lambda s: s.depth, default=page.where)
            places.append((Where(inner.file, inner.line), problem.text, problem.hint))
        if page.figures:
            rows = [text for put in page.placed.puts for text in put.texts]
            lines = inks(page.placed)
        for figure in page.figures:
            wide, _ = edges(page.placed.style)
            hint = wide.hint(_FEWER)
            places += [
                (at(figure.device), f"in the figure of {figure.device}, {text}", hint)
                for text in figures.crowded(figure, page.placed.style, rows, lines)
            ]
        places += [(at(tag), text, hint) for tag, text, hint in _unfit(page)]
        for where, text, hint in places:
            found.append(
                finding(
                    "page-crowded",
                    where,
                    problem=f"on page {page.label}, {text}",
                    hint=(hint or usual) + ". The page draws either way",
                    level="warning",
                )
            )
    return found


def _unfit(page: Page) -> Iterator[tuple[str, str, str]]:
    """Yield the device, the problem and the hint for each figure of *page* that is too big, and for figures that are too many.

    The columns of figures beside rows start at the right edge, so too many figures
    reach the column of the line numbers. On a sheet with no rows they start at the
    left, and a figure that is too wide reaches past the right edge.
    """
    style = page.placed.style
    frame, (wide, tall) = Frame(style), edges(style)
    rows, inner, past = frame.rows, frame.inner, []
    for figure in page.figures:
        ink = figure.ink
        if ink.y + ink.h > frame.title.y + 1e-9:
            problem = f"the figure of {figure.device} is too tall for the sheet"
            yield figure.device, problem, tall.hint()
        elif ink.x < rows.x - 1e-9 or ink.x + ink.w > inner.x + inner.w + 1e-9:
            # A figure moves left onto the grid, by less than one unit.
            if ink.w > rows.w - style.figure_edge - style.grid:
                yield (
                    figure.device,
                    f"the figure of {figure.device} is too wide for the sheet",
                    wide.hint(f"shorten the description of {figure.device}"),
                )
            else:
                past.append(figure.device)
    if past:
        problem = f"there are too many figures, so there is no room for {', '.join(past)}"
        yield past[0], problem, wide.hint(_FEWER)


def _shown_left(built: BuiltProject, pages: tuple[Page, ...]) -> list[Finding]:
    """Return a warning for each device in the `show=` of a sheet that has no figure on its pages."""
    drawn = {(page.number, figure.device) for page in pages for figure in page.figures}
    hint = "leave it out of show=. A row draws it already, or no wire ends at it"
    return [
        finding("show-item", mark, hint=hint, level="warning")
        for sheet in built.sheets
        for tag, mark in sheet.marks
        if (sheet.number, tag) not in drawn
    ]


def _notes_left(built: BuiltProject, pages: tuple[Page, ...]) -> list[Finding]:
    """Return a warning for each `note=` on a spare conductor that no page prints.

    The check reads the notes on the pages. So it covers every reason that
    a note can be left out, such as a cable or a sensor that no row draws.
    """
    printed = {
        (glyph.device, line)
        for page in pages
        for glyph in page.placed.grid.glyphs
        for line in glyph.notes
    }
    cables = {cable.tag for cable in built.cables}
    cords = {device.tag for device in built.devices if device.premade}
    found = []
    for note in built.notes:
        if (note.tag, note.printed) in printed:
            continue
        if note.tag in cables:
            draw = f"name a core of {note.tag} in a wire() header"
        elif note.tag in cords:
            draw = f"mount {note.tag} on a device that a row names"
        else:
            draw = f"name {note.tag} in a row"
        found.append(
            finding(
                "note-not-drawn",
                Where(note.file, note.line),
                problem=f'no page prints the note "{note.printed}" of {note.tag}',
                hint=f"{draw}, or remove note= from .spare()",
                level="warning",
            )
        )
    return found


def _comments_left(built: BuiltProject, grids: Mapping[int, Grid]) -> list[Finding]:
    """Return a warning for each `comment()` on a block or an end that its sheet does not draw.

    A load, a sense or a feed takes no track when another row of the sheet
    draws each terminal that it names. It draws nothing either when it names
    a bank and no wire ends there, as a feed of the bank that its block
    starts from. A block that holds only such ends takes no track.
    """

    def inside(
        items: Iterable[BuiltPower | BuiltRow | BuiltEnd],
    ) -> Iterator[BuiltPower | BuiltRow | BuiltEnd]:
        for item in items:
            yield item
            if not isinstance(item, BuiltEnd):
                yield from inside(item.body)

    found: list[Finding] = []
    for sheet in built.sheets:
        grid = grids[sheet.number]
        drawn = Counter((each.file, each.line, each.comment or "") for each in grid.ranges)
        pins_drawn = {port.pin for cell in grid.cells.values() for port in cell.ports}
        said: Counter[tuple[str, int, str]] = Counter()
        # The comments whose row names a terminal that the sheet draws.
        elsewhere: set[tuple[str, int, str]] = set()
        for item in inside(sheet.blocks):
            if not item.comment or not item.comment.strip():
                continue
            key = (item.file, item.line, item.comment)
            said[key] += 1
            ends = [each for each in inside([item]) if isinstance(each, BuiltEnd)]
            refs = [ref for each in ends for ref in part_refs(each.item)]
            if any(pin.pin in pins_drawn for ref in refs for line in ref.pins for pin in line):
                elsewhere.add(key)
        for key in (said - drawn).elements():
            file, line, text = key
            found.append(
                finding(
                    "comment-not-drawn",
                    Where(file, line),
                    problem=f'no page prints the comment "{text}", because no page draws this row',
                    hint=(
                        "another row draws the same terminal. Put the comment above that row, or"
                        " remove it"
                        if key in elsewhere
                        else "no wire ends at this row, so there is nothing to draw. Put the"
                        " comment above another row, or remove it"
                    ),
                    level="warning",
                )
            )
    return found


def _marks_left(built: BuiltProject, pages: tuple[Page, ...]) -> list[Finding]:
    """Return an info for each wire whose mark (`BuiltWire.mark`) no page prints.

    A line that the wire shares with other wires prints no mark
    (`ferrule.grid.layers.marked`). A page can also leave the wire out, as
    the wire to a coil that no row draws.
    """
    wanted = [wire for wire in built.wires if wire.mark]
    if not wanted:
        return []
    printed = {
        wire
        for page in pages
        for wires in marked(page.placed.grid, built).values()
        for wire in wires
    }
    on_figure = figures.pin_marks(built)
    for page in pages:
        for figure in page.figures:
            for terminal in figure.terminals:
                if terminal.mark:
                    printed.update(on_figure[PinId(figure.device, terminal.pin)][1])
    return [
        finding(
            "mark-not-drawn",
            Where(wire.file, wire.line),
            problem=f"no page prints {' '.join(wire.mark)} beside the wire from {wire.start} to {wire.end}",
            hint="find this wire in the wire list, which prints it. To print it on a page, draw the "
            "wire on a line of its own",
            level="info",
        )
        for wire in wanted
        if wire.id not in printed
    ]


def _interlocks_left(built: BuiltProject, pages: tuple[Page, ...]) -> list[Finding]:
    """Return an info for each two devices of a mechanical interlock that no page draws a mark between.

    A mark with no room has its `page-crowded` warning, so it counts as drawn here.
    """
    marked = {
        frozenset((glyph.device, glyphs[other].device))
        for glyphs in (page.placed.grid.glyphs for page in pages)
        for glyph in glyphs
        for other in glyph.interlocked
    }
    return [
        finding(
            "interlock-not-drawn",
            held.where,
            problem=f"no page shows that {held.name} interlocks {one} and {two}",
            hint=f"to print the mark, write the row of {one} and the row of {two} one after the "
            "other, to the same motor or terminals. If they stand apart on purpose, change nothing",
            level="info",
        )
        for held in built.interlocks
        for one, two in combinations(held.hosts, 2)
        if frozenset((one, two)) not in marked
    ]


def _earths(built: BuiltProject, grids: list[Grid], style: Style) -> list[tuple[str, Finding]]:
    """Return the tag and a warning for each earth `.pin()` of a device with no earth pin drawn.

    The sheets draw an earth connection as a stub under a symbol of its
    device. A device counts when a sheet draws one of its parts, none of
    those symbols has an earth pin, and no row draws a pin of the entry. The
    symbol of a transformer draws its outputs with no ground, so an output
    there doesn't count as drawn. Its stub grounds the case, so an entry that
    bonds an output counts too (`earth_ends`). So does one that bonds an output at
    a ground terminal. The hint for a pin of a supply
    gives the row that draws the wire.
    """
    sources = source_pins(built)
    bonded = bonded_outputs(built)
    drawn: set[NodeId] = set()
    shown: set[str] = set()
    stubbed: set[str] = set()
    for grid in grids:
        for glyph in grid.glyphs:
            if glyph.kind in PART_KINDS and glyph.device is not None:
                shown.add(glyph.device)
                if "earth" in glyph.stubs:
                    stubbed.add(glyph.device)
        for cell in grid.cells.values():
            load = cell.glyph is not None and grid.glyphs[cell.glyph].kind == "end"
            drawn |= {
                port.pin
                for port in cell.ports
                if port.pin is not None and not (load and port is cell.e and port.pin in sources)
            }
    found: list[tuple[str, Finding]] = []
    for device in built.devices:
        if device.drawn_as == "block" or device.tag not in shown:
            continue
        for entry in device.pinned:
            rail = _earth_of(built, device.tag, entry)
            if rail is None:
                continue
            bonds = any(device.points.get(pin) in bonded for pin in entry.pins)
            if device.tag in stubbed and not bonds:
                continue
            if any(PinId(device.tag, pin) in drawn for pin in entry.pins):
                continue
            pins = ", ".join(str(PinId(device.tag, pin)) for pin in entry.pins)
            # A second minus screw is no Source pin, and it is on the point that the bond grounds.
            supply = next(
                (
                    p
                    for p in entry.pins
                    if PinId(device.tag, p) in sources or device.points.get(p) in bonded
                ),
                None,
            )
            warning = finding(
                "earth-not-drawn",
                Where(entry.file, entry.line),
                problem=("" if bonds else f"no symbol of {device.tag} has an earth pin, so ")
                + f"no sheet draws the wire from {pins} to {rail[0]}",
                hint=row_hint(
                    PinId(device.tag, supply), rail[1], rail[0] if rail[0] != rail[1] else None
                )
                if supply is not None
                else (
                    f"give a part of the type of {device.tag} a symbol that has an earth"
                    f" pin: {', '.join(_earthed(style))}. The wire list has the wire either way"
                ),
                level="warning",
            )
            found.append((device.tag, warning))
    return found


def _earth_of(built: BuiltProject, tag: str, entry: BuiltPin) -> tuple[str, str] | None:
    """Return the text of the far end of *entry* and the name of its earth rail, or None when it is no such entry.

    *entry* is a `.pin()` of the device *tag*. It counts when it names an earth rail, or when it bonds
    an output at a ground terminal. The wire of a bond is on the point of the earth, and the
    output is not.
    """
    earth = {rail.name for rail in built.rails if rail.earth}
    if isinstance(entry.target, BuiltRailRef):
        return (entry.target.name, entry.target.name) if entry.target.name in earth else None
    if not isinstance(entry.target, BuiltPartRef | BuiltBankRef):
        return None
    points = next(device.points for device in built.devices if device.tag == tag)
    rails = {p.id: r.name for p in built.points for r in p.rails if r.name in earth}
    for wire in built.wires:
        for pin, far in ((wire.start, wire.end), (wire.end, wire.start)):
            if (
                wire.sheet is None
                and wire.point is not None
                and wire.point in rails
                and isinstance(pin, PinId)
                and pin.tag == tag
                and pin.pin in entry.pins
                and points.get(pin.pin) != wire.point
                and tag_of(far) == entry.target.device
            ):
                return str(far), rails[wire.point]
    return None


def _principles(built: BuiltProject, style: Style) -> list[Finding]:
    """Return a warning for each principle of the look that a size of *style* breaks."""
    return [
        finding(
            "look-principle",
            Where(built.file or "", 0),
            problem=f"the style breaks principle {each.principle} of the look: {each.text}",
            hint=(
                "set the size from the look with ferrule.style.looked(), or keep it if the"
                " drawing needs it. The pages draw either way"
            ),
            level="warning",
        )
        for each in principles.broken(style)
    ]


def _titles(built: BuiltProject, pages: tuple[Page, ...], style: Style) -> list[Finding]:
    """Return a `title-crowded` warning for each page whose title band has a text wider than its cell.

    The warning names the captions of those cells and points at the
    page's sheet. The page still draws, and the text runs over the line
    at the end of its cell.
    """
    wide, _ = edges(style)
    found: list[Finding] = []
    for page in pages:
        cells = title_cells(
            built.project,
            page.placed.grid.title,
            page.label,
            page.continued,
            built.title_block,
            style,
        )
        if not (over := title_overflow(cells, style)):
            continue
        names = ", ".join(cell.caption for cell in over)
        hint = wide.hint(
            f"shorten the text of {names}, or shorten or leave out title-block texts of `Project(...)`"
        )
        found.append(
            finding(
                "title-crowded",
                page.where,
                problem=f"on page {page.label}, the title band has no room for the text of {names}",
                hint=f"{hint}. The page draws either way",
                level="warning",
            )
        )
    return found


def _earthed(style: Style) -> list[str]:
    """Return the name of each symbol of the set of *style* that has an earth pin."""
    return sorted(
        name for name in symbols.SYMBOLS[style.symbol_set] if "earth" in stubs(name, 1, style)
    )
