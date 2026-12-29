"""Draw every sheet of a built project as whole pages, from the grid.

`package(built)` returns each page of the project: the placed grid of its
rows, the figures of its block devices, its cross-references and the line
numbers that its border prints. `draw(built, page)` returns the scene of
one page. A sheet with no rows is a page with its border and its figures.

`package()` first gives a figure to each wired device that no row draws
(`ferrule.grid.boxed`). The steps then read that build:

1. Compose the grid of each sheet (`ferrule.grid.sheet.composed`).
2. Cut each grid into the pages that fit (`ferrule.grid.cut`). The measure
   places a page with a stand-in for each reference, and it keeps the page
   left of the figures that stand at the right edge of that page.
3. Place the figures (`ferrule.figures.place`). It reads which pins the
   rows of each page draw, and no place of a row.
4. Place each page (`ferrule.grid.place`).
5. Read the place of each part, each arrow and each terminal of a figure
   from the placed pages, and give each reference its text
   (`ferrule.xref`).

Steps 2 and 3 depend on each other. The figures of a page take width that
its rows cannot use, and the pins that the rows of a page draw say which
figures stand on it. The pages also say how wide the widest reference is,
because it prints the longest page number. The reference beside a part of a
block names the figure on each page whose rows draw that part, and the
pages say how many that is. So `package()` repeats steps 2 and 3. For each
page that the cut tries, it places the figures that this page would have if
the other pages were those of the pass before (`_Beside`). In the first pass,
each sheet is one page, a reference has room for one page, and the page
numbers are those of the sheets. `package()` stops when no page has
figures wider than the cut left room for, no page number is longer than
the cut counted, and no part of a block is on more pages than the cut counted.

A figure can turn out wider than the cut left room for, because the other
pages changed. The next pass then keeps that width for the page with the same
number and the same pins. Those widths, the width of the widest reference and
the pages counted for each pin only grow from one pass to the next,
so the passes end. A cut can also ask for a sheet that is composed again, with its
rows apart or with an arrow at a pin. The same pass then cuts the sheet again. A sheet
keeps its arrows and stays apart, and it has a limited number of pins, so that ends too. A reference can
keep room for a page that an earlier pass had and a later pass did
not. That room stays blank.

Where things stand on a page:

- The rows start at the top left corner of `Frame.rows`.
- The figures stand in a column at the top of the right edge of that room.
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
they move nothing on the other pages. They start on the page of a sheet that
has no rows, left of its figures. A sheet with rows gets a page of its own
for them, after the pages of its rows.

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
each page whose title band has a text wider than its cell, and the error
`pages-not-settled` when the cuts of the sheets do not settle. The pages
still draw.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import combinations
from typing import NamedTuple, TypeAlias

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
    not_clean,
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
    figure_ref,
    figured_pins,
    line_ends,
    pages_with,
    part_pins,
    refs_at,
    room,
)
from ferrule.grid.sheet import composed, edges, measure
from ferrule.grid.symbol import stubs
from ferrule.grid.uses import Crossed, Uses
from ferrule.ids import BankId, CoreId, NodeId, PinId, RailId, TerminalId, tag_of
from ferrule.rows import CLEAR
from ferrule.scene import Box, Group, Item, Scene, Text
from ferrule.shown import Shown, laid
from ferrule.style import STYLE, Style

# How many passes `package()` makes before it gives up. Each pass after the first makes room for
# a wider figure, a longer page number or a reference that lists more figures, so a few passes are
# enough. A pass can cut a sheet several times (`_composed_again`). More passes than this mean a
# defect in `package()` and no mistake in a drawing, and the package reports `pages-not-settled`.
_PASSES = 12


@dataclass(frozen=True)
class Page:
    """One page of a package.

    `number` is the number of the page's sheet. `placed` holds the rows,
    with every reference. `figures` holds the figures of the page's block
    devices, each with its zones. `lines` holds the number of each line
    of the page that a reference names (`xref.line_of`). `cited` holds the
    number of the page that each reference of the package names, by the
    text of the reference, such as "4.1" for "(4.1-06)". `tables` holds the
    tables of strips that the page draws. `note` says that
    the page may be wrong, when the build or the drawing of the package
    has an error.
    """

    number: int
    placed: Placed
    figures: tuple[FigurePlace, ...] = ()
    lines: frozenset[int] = frozenset()
    cited: Mapping[str, str] = field(default_factory=dict)
    tables: tuple[Group, ...] = ()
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
    The sheets are cut again while a figure needs
    more room, a page number gets longer or a pin is on more pages than
    its references made room for. When that does not settle,
    the package keeps the last pages and reports `pages-not-settled`.
    """
    built, goes, printed = boxed(built)
    grids = {sheet.number: composed(built, sheet, style) for sheet in built.sheets}
    labels = {str(number) for number in grids}
    ends = Uses(built).ends
    # What the rows of each page of the last pass draw. At first each sheet is one page.
    rows = {str(number): _drawn(built, number, grid) for number, grid in grids.items()}
    # The width of the figures that a pass found wider than the cut left room for.
    grown: dict[_Key, float] = {}
    drawn_on: dict[PinId, frozenset[str]] = {}
    settled = False
    for _ in range(_PASSES):
        while True:
            held = room(built, list(grids.values()), labels, style, drawn_on)
            # No page has a smaller pitch than the whole sheet.
            spaced = {
                number: pitched(grid, entries(grid, built, held, style)[0], style)
                for number, grid in grids.items()
            }
            beside = _Beside(built, rows, grown, held, goes, style)
            over = measure(built, style, held, beside.width)
            cuts = {
                sheet.number: cut(spaced[sheet.number], built, over)
                if sheet.blocks
                else Cut((spaced[sheet.number],))
                for sheet in built.sheets
            }
            # Each time, a sheet gets its rows apart or an arrow at one more pin or name, and it
            # keeps both. So this ends, and `_PASSES` does not count it.
            again = _composed_again(built, grids, cuts, ends, style)
            if not again:
                break
            grids |= again
        numbered = [(number, grid) for number, found in cuts.items() for grid in found.pages]
        rows = {grid.label: _drawn(built, number, grid) for number, grid in numbered}
        drawn = _figures(built, rows, held, goes, style)
        wider: list[str] = []
        for _, grid in numbered:
            wide = figures.width(drawn.get(grid.label, ()), style)
            if wide > beside.width(grid) + 1e-9:
                grown[grid.label, rows[grid.label]] = wide
                wider.append(grid.label)
        longer = _labels(cuts) - labels
        # One of the pages is the box's own, so its reference needs more room only when a pin is
        # on a second page.
        more = {
            pin: both
            for pin, pages in _drawn_on(rows, drawn).items()
            if len(both := pages | drawn_on.get(pin, frozenset())) > 1 and both != drawn_on.get(pin)
        }
        if not wider and not more and not _wider(labels | longer, labels, style):
            settled = True
            break
        labels |= longer
        drawn_on |= more
    placed = [
        (
            number,
            place(
                grid,
                entries(grid, built, held, style)[0],
                style,
                Frame(style).room(beside.width(grid)),
            ),
        )
        for number, found in cuts.items()
        for grid in found.pages
    ]
    pages = _refer(built, placed, drawn, _drawn_on(rows, drawn), held, style)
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
    findings += _titles(built, pages, style)
    if not settled:
        # The last pass still changed these pages.
        named = [label for pages in more.values() for label in pages]
        changed = {label.split(".")[0] for label in [*wider, *longer, *named]}
        findings.append(_unsettled(built, changed))
    note = not_clean([*built.findings, *findings])
    return Package(tuple(replace(page, note=note) for page in pages), tuple(findings))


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


def _unsettled(built: BuiltProject, changed: set[str]) -> Finding:
    """Return the error for pages that did not settle in `_PASSES` passes.

    It points at the first sheet whose pages the last pass still changed,
    by its figures or its page numbers, or else at the first sheet.
    """
    sheet = next((s for s in built.sheets if str(s.number) in changed), built.sheets[0])
    return finding(
        "pages-not-settled",
        Where(sheet.file, sheet.line),
        problem=f"the pages did not settle in {_PASSES} passes, and they draw as the last pass cut them",
        hint="this is a bug in ferrule. Please report it with the drawing file",
    )


def draw(built: BuiltProject, page: Page) -> Scene:
    """Return the scene of *page* in the style that it was placed with: its border, its rows and its figures.

    The note of the page stands in the margin above the border.
    """
    grid, style = page.placed.grid, page.placed.style
    frame = Frame(style)
    # No reference names a line of a page that has only tables, so it prints no line numbers.
    span = None if page.tables and not page.figures else frame.span
    edge = border(
        built.project,
        grid.title,
        grid.label,
        page.continued,
        page.lines,
        span,
        style,
        built.title_block,
    )
    items: list[Item] = [Group(("border",), tuple(edge))]
    items += draw_rows(page.placed, built).items
    items += [figures.draw(figure, style) for figure in page.figures]
    items += page.tables
    items += _links(page)
    items += page_note(page.note, style)
    return Scene(
        style.page_width, style.page_height, tuple(items), fit_dashes=True, page=page.label
    )


def _links(page: Page) -> list[Group]:
    """Return the area of a link over each reference of *page*, to the page that the reference names.

    The references are on the rows, at the terminals of the figures, in
    the notes of the figures and in the tables. "(not drawn)" names no page.
    """
    placed, style = page.placed, page.placed.style
    texts = [
        text
        for put in placed.puts
        if placed.entries[put.entry].layer == "references"
        for text in put.texts
    ]
    for figure in page.figures:
        named = [*figure.noted(style), *(terminal.zone for terminal in figure.terminals)]
        texts += [Text(t.x, t.y, t.text, t.role, t.anchor) for t in named if t is not None]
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


def _labels(cuts: Mapping[int, Cut]) -> set[str]:
    return {grid.label for found in cuts.values() for grid in found.pages}


def _wider(labels: set[str], than: set[str], style: Style) -> bool:
    """Say whether the widest reference to a page of *labels* is wider than the widest to a page of *than*."""
    return xref.widest(labels, style) > xref.widest(than, style) + 1e-9


def _pins(grid: Grid) -> list[NodeId]:
    """Return each pin that the rows of *grid* draw, from the top track down and then from left to right."""
    found: list[NodeId] = []
    for _, glyph in _in_order(grid):
        if glyph.kind in NAME_KINDS:
            continue
        for at in cells_of(glyph):
            found += [port.pin for port in grid.cells[at].ports if port.pin is not None]
    return found


def _numbered(built: BuiltProject, grid: Grid) -> list[NodeId]:
    """Return each pin that only a figure shows and that a name of *grid* gives.

    That is an output by the number of its point, such as "PS1 / 1", and the
    pin of a device that no row draws at an arrow.
    """
    outputs = source_pins(built)
    numbers = {point.id for point in built.points if point.origin != "rail"}
    return [
        pin
        for at in sorted(grid.cells)
        for port in grid.cells[at].ports
        if port.point in numbers
        for pin in port.names
        if pin in outputs or grid.cells[at].token == "arrow"
    ]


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


class _Drawn(NamedTuple):
    """What the figures of a page depend on.

    `number` is the number of the sheet, `pins` holds the pins that the rows
    draw (`_pins`), `named` the outputs that a name gives by a number
    (`_numbered`), and `ends` the pins that a text at the end of a line
    stands for (`ferrule.grid.refs.line_ends`).
    """

    number: int
    pins: tuple[NodeId, ...]
    named: tuple[NodeId, ...]
    ends: tuple[PinId, ...]


_Key: TypeAlias = tuple[str, _Drawn]
"""The number of a page as it prints, and what its rows draw."""


def _drawn(built: BuiltProject, number: int, grid: Grid) -> _Drawn:
    ends = tuple(pin for each in line_ends(grid, figured_pins(built)) for pin in each.figured)
    return _Drawn(number, tuple(_pins(grid)), tuple(_numbered(built, grid)), ends)


def _figures(
    built: BuiltProject,
    pages: Mapping[str, _Drawn],
    held: Room,
    goes: Mapping[NodeId, str],
    style: Style,
) -> dict[str, tuple[FigurePlace, ...]]:
    """Return the figures of each page of *pages*, which are in the order of the package, by the page's number."""
    order = [(label, page.number) for label, page in pages.items()]
    pins = {label: page.pins for label, page in pages.items()}
    named = {label: page.named for label, page in pages.items()}
    rows = Frame(style).rows
    ends = {pin for page in pages.values() for pin in page.ends}
    origin = (rows.x, rows.y)
    drawn = figures.place(built, order, pins, named, goes, ends, held.widest, origin, style)
    for found in drawn.values():
        # A jumper on the stub of a pin of another point is a bug in ferrule, so this raises.
        figures.board(found, style)
    return drawn


@dataclass(frozen=True)
class _Beside:
    """Says how much width the figures of a page take at its right edge, in one pass of `package()`.

    `pages` holds what the pages of the pass before draw, and `grown` the
    widths that an earlier pass found too small. `found` holds each width
    that this pass has worked out.
    """

    built: BuiltProject
    pages: Mapping[str, _Drawn]
    grown: Mapping[_Key, float]
    held: Room
    goes: Mapping[NodeId, str]
    style: Style
    found: dict[_Key, float] = field(default_factory=dict)

    def width(self, page: Grid) -> float:
        """Return the width that the figures of *page* take when the other pages are those of the pass before.

        A pin that *page* draws is on none of the other pages then.
        """
        sheet = int(page.label.partition(".")[0])
        here = _drawn(self.built, sheet, page)
        key = (page.label, here)
        if key not in self.found:
            pins, named, ends = set(here.pins), set(here.named), set(here.ends)
            pages = {
                label: each._replace(
                    pins=tuple(pin for pin in each.pins if pin not in pins),
                    named=tuple(pin for pin in each.named if pin not in named),
                    ends=tuple(pin for pin in each.ends if pin not in ends),
                )
                for label, each in self.pages.items()
            }
            pages[page.label] = here
            # The pages of a sheet are 4, 4.1, 4.2 and so on. The sheets are in the order of the build.
            sheets = [each.number for each in self.built.sheets]
            order = sorted(pages, key=lambda p: (sheets.index(pages[p].number), len(p), p))
            tried = {label: pages[label] for label in order}
            drawn = _figures(self.built, tried, self.held, self.goes, self.style)
            self.found[key] = figures.width(drawn.get(page.label, ()), self.style)
        return max(self.found[key], self.grown.get(key, 0.0))


def _drawn_on(
    rows: Mapping[str, _Drawn], drawn: Mapping[str, tuple[FigurePlace, ...]]
) -> dict[PinId, frozenset[str]]:
    """Return the pages whose rows draw each pin of the figures in *drawn*, by the pin's id, such as PLC1:X1.

    *rows* holds what the rows of each page draw.
    """
    found: dict[PinId, set[str]] = {}
    for label, placed in drawn.items():
        here = set(rows[label].pins)
        for figure in placed:
            for terminal in figure.terminals:
                if (pin := PinId(figure.device, terminal.pin)) in here:
                    found.setdefault(pin, set()).add(label)
    return {pin: frozenset(pages) for pin, pages in found.items()}


def _refer(
    built: BuiltProject,
    placed: list[tuple[int, Placed]],
    drawn: Mapping[str, tuple[FigurePlace, ...]],
    drawn_on: Mapping[PinId, frozenset[str]],
    held: Room,
    style: Style,
) -> tuple[Page, ...]:
    """Return the pages of *placed* with the text of each reference, and the figures with their zones.

    *drawn_on* holds the pages whose rows draw each pin of a figure (`_drawn_on`).
    """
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
    for _, put in placed:
        grid = put.grid
        label = grid.label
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
        for figure in drawn.get(label, ()):
            for terminal in figure.terminals:
                key = (figure.device, terminal.pin)
                on_figure.setdefault(key, {})[label] = figures.spot(label, terminal)
    # Each place that a reference names. The border numbers the lines of these places.
    seen: set[xref.Spot] = set()

    def figures_of(parts: list[list[PinId]]) -> str:
        """Return the reference to the figure on each page whose rows draw one of *parts*, each as its pins.

        The rest of the figures of the device are copies for other parts. The figure beside the
        rows names a row or the figure of each of those, so the list leaves them out.
        `Room.on_pages` counts the pages.
        """
        spots: dict[str, xref.Spot] = {}
        for pins in parts:
            places = on_figure.get((pins[0].tag, pins[0].pin), {})
            for label in pages_with(drawn_on, pins):
                spots.setdefault(label, places[label])
        cited = [xref.cite(spots[label], style, seen) for label in drawn if label in spots]
        return " ".join(cited) or xref.NOT_DRAWN

    def terminal_of(label: str, key: tuple[str, str]) -> str:
        """Return the reference to the terminal of *key* on a figure of page *label*, or else on the first figure."""
        spots = on_figure.get(key)
        if not spots:
            return xref.NOT_DRAWN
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

    def text(put: Placed, cite: Cite, under: dict[int, tuple[xref.XRef, ...]]) -> Entry | None:
        """Return the entry that *cite* stands for on *put*, or None for an entry that prints nothing."""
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
            case "figure":
                said = figures_of(part_pins(grid, glyph, devices))
                return figure_ref(cite.glyph, glyph, said, style)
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
                return refs_at(at, " ".join(dict.fromkeys(said))) if said else None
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

    pages: list[tuple[int, Placed]] = []
    for number, put in placed:
        cites = entries(put.grid, built, held, style)[1]
        under: dict[int, tuple[xref.XRef, ...]] = {}
        new: dict[int, Entry] = {}
        for index in sorted(cites):
            cite = cites[index]
            entry = text(put, cite, under)
            new[index] = replace(put.entries[index], text="") if entry is None else entry
        for glyph, lines in under.items():
            count = sum(1 for cite in cites.values() if (cite.glyph, cite.kind) == (glyph, "part"))
            if len(lines) > count:
                name = put.grid.glyphs[glyph].text
                raise AssertionError(f"{name} prints {len(lines)} references in room for {count}")
        pages.append((number, reworded(put, new)))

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

    def referred(label: str, figure: FigurePlace) -> FigurePlace:
        """Return *figure*, on page *label*, with the text of each zone and of its note."""
        terminals = tuple(
            replace(t, zone=replace(t.zone, text=row_of(label, (figure.device, t.pin))))
            if t.zone is not None
            else t
            for t in figure.terminals
        )
        note = figure.note
        if note is not None:
            runs = [(run, terminal_of(label, (figure.device, run.first))) for run in figure.rest]
            note = replace(note, text=figures.note_text(runs))
        return replace(figure, terminals=terminals, note=note)

    shown = {
        label: tuple(referred(label, figure) for figure in found) for label, found in drawn.items()
    }
    # A reference can name a place on a page before or after its own, so the lines of
    # each page are known only when every page has its references.
    lines: dict[str, set[int]] = {}
    for spot in seen:
        lines.setdefault(spot.sheet, set()).add(xref.line_of(spot, style))
    cited = {xref.cite(spot, style): spot.sheet for spot in seen}
    return tuple(
        Page(
            number,
            put,
            shown.get(put.grid.label, ()),
            frozenset(lines.get(put.grid.label, ())),
            cited,
        )
        for number, put in pages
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

    def room(page: Page | None) -> Box:
        """Return the room for tables on *page*, left of its figures, or on a page with none."""
        frame, gap = Frame(style), CLEAR * style.grid
        taken = figures.width(page.figures, style) if page is not None else 0.0
        x, y = frame.inner.x + gap, frame.inner.y + gap
        return Box(x, y, frame.inner.w - 2 * gap - taken, frame.title.y - gap - y)

    at = cableends.cable_ends(ends)

    def items(listed: list[BuiltStrip | BuiltCable]) -> list[striptable.Table | cablesheet.Drawn]:
        """Return what a sheet draws for each of *listed*. The cables are in line when that fits on a page."""
        wide = room(None).w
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
    # Two sheets with one number are a finding, and `package()` draws only the last of them.
    for sheet in {sheet.number: sheet for sheet in built.sheets}.values():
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
            if table.width > room(None).w:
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
        if sheet.blocks:
            # A grid with no cells, so the page can draw nothing of the rows.
            empty = Grid(str(sheet.number), sheet.title or "", (), 0, {}, (), 0, 0)
            first = Page(sheet.number, place(empty, (), style))
            before = len(own)
        else:
            first, before = out.pop(), 0
        for k, placed in enumerate(laid(tables, room(first), room(None), style)):
            n = before + k
            grid = first.placed.grid
            label = f"{sheet.number}.{n}" if n else str(sheet.number)
            put = replace(first.placed, grid=replace(grid, label=label, piece=(n, 0)))
            page = first if k == 0 else Page(sheet.number, put)
            out.append(
                replace(page, placed=put, tables=tuple(placed), cited={**page.cited, **cited})
            )
    return tuple(out), findings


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
    names and arrows that a page cut adds, it points at the sheet. Figures
    that don't fit on the page have a warning too (`_unfit`).
    """
    sheets = {sheet.number: sheet for sheet in built.sheets}
    usual = "give the text room, such as with a shorter description or a row of its own"
    found: list[Finding] = []
    for page in pages:
        grid = page.placed.grid
        sheet = sheets[page.number]
        places: list[tuple[Where, str, str]] = []
        for problem in page.placed.problems:
            if problem.kind != "crowded":
                continue
            ranges = [s for s in grid.ranges if s.track <= problem.track < s.stop]
            inner = max(ranges, key=lambda s: s.depth, default=sheet)
            places.append((Where(inner.file, inner.line), problem.text, problem.hint))
        if page.figures:
            rows = [text for put in page.placed.puts for text in put.texts]
            lines = inks(page.placed)
        for figure in page.figures:
            wide, _ = edges(page.placed.style)
            hint = wide.hint(_FEWER)
            places += [
                (Where(sheet.file, sheet.line), f"in the figure of {figure.device}, {text}", hint)
                for text in figures.crowded(figure, page.placed.style, rows, lines)
            ]
        places += [(Where(sheet.file, sheet.line), *each) for each in _unfit(page)]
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


def _unfit(page: Page) -> Iterator[tuple[str, str]]:
    """Yield the problem and the hint for each figure of *page* that is too big, and for figures that are too many.

    The columns of figures start at the right edge, so too many figures
    reach the column of the line numbers.
    """
    style = page.placed.style
    frame, (wide, tall) = Frame(style), edges(style)
    rows, past = frame.rows, []
    for figure in page.figures:
        ink = figure.ink
        if ink.y + ink.h > frame.title.y + 1e-9:
            yield f"the figure of {figure.device} is too tall for the sheet", tall.hint()
        elif ink.x < rows.x - 1e-9:
            # A figure moves left onto the grid, by less than one unit.
            if ink.w > rows.w - style.figure_edge - style.grid:
                yield (
                    f"the figure of {figure.device} is too wide for the sheet",
                    wide.hint(f"shorten the description of {figure.device}"),
                )
            else:
                past.append(figure.device)
    if past:
        problem = f"there are too many figures, so there is no room for {', '.join(past)}"
        yield problem, wide.hint(_FEWER)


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
    sheets = {sheet.number: sheet for sheet in built.sheets}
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
        sheet = sheets[page.number]
        names = ", ".join(cell.caption for cell in over)
        hint = wide.hint(
            f"shorten the text of {names}, or shorten or leave out title-block texts of `Project(...)`"
        )
        found.append(
            finding(
                "title-crowded",
                Where(sheet.file, sheet.line),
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
