"""Check the grid of each ladder sheet (`ferrule.grid`) against the build.

`grid()` composes the grid of a sheet from the built project. `check()`
then reads the nets from the cells alone and compares them with the wires
of the build. The tests run both over Tumbler, the pump, the drawings of
`tests/test_shapes.py`, the probe drawings of `tests/probes.py` and
drawings that Hypothesis composes. `flaws()` adds the rules that the
check does not read from the cells. `silent()` takes each glyph away
and asks the check to report it. `tests/test_grid_return.py` holds the
tests of the return side of a load.

The usual run composes a fixed set of Hypothesis drawings. `make
test-hypothesis` composes many more, and other ones on each run.
"""

from __future__ import annotations

import hashlib
import itertools
import random
import re
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence, Set
from dataclasses import replace
from pathlib import Path
from typing import assert_never, get_args

import page_checks
import probes
import pytest
import test_shapes as shapes
from crossed import HYPOTHESIS, covering
from grid_shapes import FOUND, ORACLE, ORDERS, OVERLAPS, REWRITES, RINGS, SHORTS
from hypothesis import given, settings
from hypothesis import strategies as st
from once import (
    drawn_twice,
    premade_faults,
    premade_rules,
    shared_faults,
    span_faults,
    spare_faults,
    spares_once,
    tied_pins,
    uncabled,
    undrawn,
    unspanned,
)
from random_shapes import drawings, nestings
from stamps import count_faults, exact_way, leg_faults, link_faults, links_of, sheet_faults
from terminal_faults import unexpected
from test_build import build_text
from texts import printed, wire_id_of
from ways import STYLES

import ferrule
from ferrule import symbols
from ferrule.built import (
    BuiltBankRef,
    BuiltBranches,
    BuiltDevice,
    BuiltEnd,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRef,
    BuiltRow,
    BuiltSheet,
    OddReturn,
    drawing_sheets,
    odd_returns,
)
from ferrule.grid import compose, stamp
from ferrule.grid.asked import users
from ferrule.grid.cells import (
    BACK,
    CAPSULES,
    CUT_KINDS,
    NAME_KINDS,
    SIDES,
    STEP,
    Cell,
    Glyph,
    GlyphKind,
    Grid,
    Link,
    Port,
    Side,
    cells_of,
    parts_of,
)
from ferrule.grid.compose import grid
from ferrule.grid.grounds import on_their_lines
from ferrule.grid.joined import rows_joined
from ferrule.grid.layers import AtSlot, layers
from ferrule.grid.nets import (
    Fault,
    Place,
    Stretch,
    check,
    check_pages,
    nets,
    stretches,
)
from ferrule.grid.page import package
from ferrule.grid.pen import Finished, Pen
from ferrule.grid.screws import Screws
from ferrule.grid.sheet import composed
from ferrule.grid.started import started
from ferrule.ids import (
    BankId,
    CoreId,
    NodeId,
    PinId,
    RailId,
    SupplyId,
    TerminalId,
    WireId,
    tag_of,
)
from ferrule.style import STYLE, Style

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
TUMBLER = EXAMPLES / "tumbler" / "tumbler.py"
PUMP = EXAMPLES / "pump" / "pump.py"


def ladders(built: BuiltProject) -> list[BuiltSheet]:
    return [sheet for sheet in built.sheets if sheet.blocks]


def _refs(item: BuiltItem) -> list[BuiltRef]:
    """Return each part reference in *item*, at any depth."""
    match item:
        case BuiltPartRef() | BuiltBankRef():
            return [item]
        case BuiltLines():
            return list(item.places)
        case BuiltBranches():
            return [ref for each in item.items for ref in _refs(each)]
        case _:
            return []


def _named(
    item: BuiltPower | BuiltRow | BuiltEnd, switched: dict[PinId, OddReturn]
) -> list[BuiltRef]:
    """Return each part reference that a row or an end under *item* names, at any depth.

    The contacts of the odd return of a load follow the load. *switched*
    holds each odd return by its Return pin. A load that has the pin on
    two lines names the contacts once.
    """
    if isinstance(item, BuiltEnd):
        found = _refs(item.item)
        for ref in found if item.kind == "load" else ():
            returns = dict.fromkeys(line[-1].pin for line in ref.pins if len(line) > 1)
            for pin in returns:
                if isinstance(pin, PinId) and pin in switched:
                    found = found + list(switched[pin].contacts)
        return found
    found = [ref for each in item.body for ref in _named(each, switched)]
    if isinstance(item, BuiltRow):
        found += [ref for each in item.items for ref in _refs(each)]
    return found


def _pin_of(node: NodeId | None) -> str | None:
    """Return the pin, the marking or the core of *node*, "" for a rail or a supply, or None."""
    match node:
        case None:
            return None
        case PinId(_, name) | TerminalId(_, name) | BankId(_, name) | CoreId(_, name):
            return name
        case RailId() | SupplyId():
            return ""
        case _:
            assert_never(node)


def _cells(ref: BuiltRef) -> tuple[tuple[NodeId | None, NodeId | None], ...]:
    """Return the pins that the cell of each line of *ref* draws, on its W side and its E side.

    A part draws the first and the last pin of a line.
    """
    return tuple(
        (line[0].pin if line else None, line[-1].pin if len(line) > 1 else None)
        for line in ref.pins or ((),)
    )


def _bare(device: BuiltDevice, output: str) -> bool:
    """Return True when the lead of *output* is bare: no wire lands on it, or a figure has its wires."""
    return device.drawn_as == "block" or device.points.get(output) is None


def _leading(built: BuiltProject, sheet: BuiltSheet) -> dict[int, list[PinId | None]]:
    """Return the output pins that the page draws at a load of *sheet*, by the id of the load's reference.

    None stands for an output with a bare lead, which no cell names.

    The first load of the package that names a primary of a device draws every
    output of the device. A device with a figure draws them only when it is a
    transformer, and then with bare leads.
    """
    devices = {
        d.tag: d
        for d in built.devices
        if d.drawn_as != "block" or any(p.symbol == "transformer" for p in d.parts)
    }
    seen: set[str] = set()
    found: dict[int, list[PinId | None]] = {}
    for each in built.sheets:
        for ref in (ref for block in each.blocks for ref in _named(block, {})):
            device = devices.get(ref.device)
            if device is None or ref.device in seen or not isinstance(ref, BuiltPartRef):
                continue
            if (ref.part, "Transform") in {(p.name, p.role) for p in device.parts}:
                seen.add(ref.device)
                if each is sheet:
                    outputs = [p for p in device.parts if p.role == "Source"]
                    found[id(ref)] = [
                        None if _bare(device, pin) else PinId(ref.device, pin)
                        for p in outputs
                        for pin in p.pins
                    ]
    return found


def flaws(found: Grid, built: BuiltProject, sheet: BuiltSheet) -> list[str]:
    """Return each rule of the grid that *found* breaks, as a sentence.

    - A glyph names the pin of each port of its cells, and no other pin. But an
      output with a bare lead has a name and no port: no wire lands on it, or
      its transformer has a figure. One glyph of the primary names all of
      them, in the order of the type.
    - No wire cell has four open sides.
    - A row or an end draws each part reference as one glyph: the same
      device, part, form and pins. So does each contact of the odd
      return of a load.
    - The first load of a transformer draws each output too, on the E side
      of the lines that have no pin there and then on lines of their own
      (`_leading`).
    - The page draws a pin once. A pin that the rows name several times
      is drawn that many times. Rows that the page joins at the pin count
      as one (`rows_joined()`).
    - Several parts of a block device can take a line in at one pin.
      Each wire into such a pin is drawn by the topmost line that brings
      it in. Each lower line that brings in the same wire leaves the W
      side of its cell empty (`drawn_twice`,
      `shared_faults`).
    - The grid draws every wire of the sheet (`undrawn`).
    - The parts of a block device on rows that follow each other are one
      span, which draws each of them on a line of its own
      (`span_faults`, `unspanned`).
    - The cores of a cable on rows that follow each other are one
      capsule, and its spare cores stand on tracks of their own, where
      no line runs (`uncabled`, `spare_faults`).
    - The cores of the pre-made cables of a pin stand next to it on its
      line (`premade_faults`).
    - The legs of the cells carry each wire along a run between its ends
      (`leg_faults`).
    - A line starts or ends at the name of each rail (`page_checks.idle_rails`).
    """
    out: list[str] = []
    # Rows that end at one place name it once (`ferrule.grid.joined`).
    built = rows_joined(built, sheet.number, found.apart)
    (sheet,) = (each for each in built.sheets if each.number == sheet.number)
    blocks = {d.tag for d in built.devices if d.drawn_as == "block"}
    # The outputs of each device that have bare leads, in the order of its type.
    bare_leads = {
        d.tag: [pin for p in d.parts if p.role == "Source" for pin in p.pins if _bare(d, pin)]
        for d in built.devices
    }
    # The names of bare leads that the glyphs of each part have.
    bare_names: dict[tuple[str | None, str | None], list[list[str]]] = {}
    for index, glyph in enumerate(found.glyphs):
        cells = [found.cells[at] for at in cells_of(glyph)]
        if any(cell.glyph != index or cell.line != i for i, cell in enumerate(cells)):
            out.append(f"the cells of glyph {index} ({glyph.text}) name another glyph or line")
        ports = [tuple(_pin_of(port.pin if port else None) for port in (c.w, c.e)) for c in cells]
        if glyph.kind == "end" and glyph.pins:
            leads = bare_leads.get(glyph.device or "", [])
            ports = [
                (w, name if name in leads else e)
                for (w, e), (_, name) in zip(ports, glyph.pins, strict=True)
            ]
            if printed := [name for _, name in glyph.pins if name in leads]:
                bare_names.setdefault((glyph.device, glyph.part), []).append(printed)
        if glyph.pins and list(glyph.pins) != ports:
            out.append(f"{glyph.text} names the pins {glyph.pins}, and its ports are {ports}")
        if not glyph.pins and any(pin for line in ports for pin in line):
            out.append(f"{glyph.text} names no pin, and its ports are {ports}")
    out += [
        f"the wire at {at} has four open sides"
        for at, cell in found.cells.items()
        if cell.token == "wire" and len(cell.sides) == 4
    ]
    switched = odd_returns(built)
    refs = [ref for block in sheet.blocks for ref in _named(block, switched)]
    leading = _leading(built, sheet)
    asked_names = {
        (ref.device, ref.part): [bare_leads[ref.device]]
        for ref in refs
        if id(ref) in leading and bare_leads[ref.device]
    }
    if bare_names != asked_names:
        out.append(f"the bare leads have the names {bare_names}, and not {asked_names}")

    def cells_of_ref(ref: BuiltRef) -> tuple[tuple[NodeId | None, NodeId | None], ...]:
        """Return the pins of each line of *ref*, with the outputs that leave it."""
        outputs = iter(leading.get(id(ref), []))
        lines = [(w, e if e is not None else next(outputs, None)) for w, e in _cells(ref)]
        return (*lines, *((None, pin) for pin in outputs))

    # Each W pin that several parts of a block device take a line in at.
    takers: dict[NodeId, set[str | None]] = {}
    for ref in refs:
        if ref.device in blocks:
            for w, _ in _cells(ref):
                if w is not None:
                    takers.setdefault(w, set()).add(ref.part)
    shared = {pin for pin, parts in takers.items() if len(parts) > 1}

    def bare(pins: tuple[tuple[NodeId | None, NodeId | None], ...]) -> tuple[object, ...]:
        return tuple((None if w in shared else w, e) for w, e in pins)

    tied = tied_pins(built)
    named = sorted(
        (
            ref.device,
            ref.part or "",
            isinstance(ref, BuiltPartRef) and ref.nc,
            bare(cells_of_ref(ref)),
        )
        for ref in refs
    )
    placed = sorted(
        (
            g.device or "",
            part or "",
            g.nc,
            bare(tuple((c.w.pin if c.w else None, c.e.pin if c.e else None) for c in cells)),
        )
        for g in found.glyphs
        if g.kind in ("part", "terminal", "core", "end", "pin")
        for part, cells in _drawn(found, g)
        # A line of a card's box that draws a free pin of a ZIPLink cable is named by no row.
        if not (g.parts and all(p.pin in tied for c in cells for p in c.ports))
    )
    if placed != named:
        out.append(f"the rows name {named}, and the glyphs are {placed}")
    out += drawn_twice([found], built, sheet)
    out += shared_faults([found], built, sheet)
    out += undrawn([found], built, sheet)
    out += span_faults(found)
    out += unspanned(found, built, sheet, lambda _: True)
    out += uncabled(found, built)
    out += premade_faults(found, built)
    out += spare_faults(found)
    out += leg_faults(found, built)
    out += link_faults(found)
    out += page_checks.idle_rails(built, found)
    # The cores of pre-made cables are left out of this count. `premade_faults` above
    # counts them: the cores of a pin stand on no more tracks than the sheet's wires that
    # land past them, so each core stands once for each wire.
    drawn = [
        p.pin
        for cell in found.cells.values()
        if cell.glyph is None or found.glyphs[cell.glyph].cable is None
        for p in cell.ports
        if p.pin is not None
    ]
    asked = [pin for ref in refs for line in cells_of_ref(ref) for pin in line if pin is not None]
    # A block that starts from such an output draws the output once more, though no row names it.
    led = {pin for pins in leading.values() for pin in pins if pin is not None}
    asked += led & {
        port.pin
        for cell in found.cells.values()
        if cell.glyph is not None and found.glyphs[cell.glyph].kind == "source"
        for port in cell.ports
    }
    # After a pin with pre-made cables, a line draws the terminal that its wire lands on, even
    # where a row names that terminal too, so the terminal stands on each line.
    lands = {
        PinId(d.tag, name): each.lands for d in built.devices for name, each in d.cords.items()
    }
    asked += [
        landing
        for ref in refs
        for line in filter(None, ref.pins)
        if len(line) > 1 and isinstance(landing := lands.get(line[-1].pin), TerminalId)
    ]
    # The line of a pin of a ZIPLink cable that no row draws holds its module terminal, even
    # where a row names that terminal too.
    cores = {
        cell.w.pin
        for cell in found.cells.values()
        if cell.glyph is not None and found.glyphs[cell.glyph].cable is not None and cell.w
    }
    free = cores & tied_pins(built)
    asked += [
        end
        for tie in built.ties
        for core, end in (tie, tie[::-1])
        if core in free and isinstance(end, TerminalId)
    ]
    # The line of a feed ends at a symbol of its terminal. The first row that goes on from the
    # terminal draws it once more, though no item of the row names it. So does the first row of
    # each block that starts at the bank, and each return with a wire of its own there. The
    # page leaves out a block that starts no line (`started`), and each block in it counts then.
    ports = [
        (found.glyphs[cell.glyph].kind, cell.w.pin, cell.w)
        for cell in found.cells.values()
        if cell.glyph is not None and cell.w is not None and cell.w.pin is not None
    ]
    ended = {pin for kind, pin, _ in ports if kind == "end"}
    drawing = started(on_their_lines(built))
    (alone,) = (each for each in drawing.sheets if each.number == sheet.number)
    used = users(alone, Screws(drawing))
    left: dict[tuple[int, NodeId], set[tuple[WireId, ...]]] = {}
    for kind, pin, port in ports:
        if kind == "derived":
            left.setdefault((used.block(port), pin), set()).add(port.wires)
    for (block, pin), wires in left.items():
        times = 1 if block else max(len(wires - {()}), 1)
        first = block or pin in ended or pin not in asked
        asked += [pin] * (times - (not first))
    for pin in sorted(set(drawn)):
        if pin in shared:
            continue
        if drawn.count(pin) != max(asked.count(pin), 1):
            out.append(
                f"{pin} is drawn {drawn.count(pin)} times, and the rows name it {asked.count(pin)} times"
            )
    return out


def without(found: Grid, index: int) -> Grid:
    """Return *found* without glyph *index* and without the lines that only that glyph holds.

    A line goes with the glyph from each open side of its cells, as far
    as the next cell that joins another line or the next glyph. A hop on
    the way becomes the wire that crosses it. So the page is what a
    composer would draw if it left the glyph out and made no other
    mistake.
    """
    cells = dict(found.cells)
    todo: list[tuple[tuple[int, int], Side]] = []
    for at in cells_of(found.glyphs[index]):
        gone = cells.pop(at)
        todo += [(at, side) for side in SIDES if side in gone.sides]
    return replace(found, cells=_erased(cells, todo))


def without_line(found: Grid, pin: str, side: Side) -> Grid:
    """Return *found* without the line at *side* of the one cell that draws *pin* and is open there."""
    ((at, cell),) = [
        (at, cell)
        for at, cell in found.cells.items()
        if side in cell.sides and pin in {str(p.pin) for p in cell.ports}
    ]
    cells = {**found.cells, at: replace(cell, sides=cell.sides.replace(side, ""))}
    return replace(found, cells=_erased(cells, [(at, side)]))


def _erased(
    cells: dict[tuple[int, int], Cell], todo: list[tuple[tuple[int, int], Side]]
) -> dict[tuple[int, int], Cell]:
    """Return *cells* without the line that leaves each cell of *todo* at its side."""
    while todo:
        (track, column), side = todo.pop()
        at = (track + STEP[side][0], column + STEP[side][1])
        back = BACK[side]
        cell = cells.get(at)
        if cell is None or back not in cell.sides:
            continue
        if cell.token == "crossing":
            cells[at] = replace(cell, token="wire", sides="NS" if back in "EW" else "EW")
            todo.append((at, side))
            continue
        sides = cell.sides.replace(back, "")
        if cell.token == "wire" and len(sides) < 2:
            del cells[at]
            todo += [(at, each) for each in SIDES if each in sides]
        else:
            cells[at] = replace(cell, sides=sides)
    return cells


def joined(found: Grid) -> set[frozenset[NodeId]]:
    """Return what *found* joins: each group of pins and rails that a reader can follow.

    A group holds the pins of one net, and the rail and the screws that
    its names give. `nets()` has the names of one point on one net. Two
    nets with the same pin or rail are one group, because a reader takes
    two drawings of one screw for one screw.
    """
    groups: list[set[NodeId]] = [
        {p.pin} for c in found.cells.values() for p in c.ports if p.pin is not None
    ]
    for net in nets(found):
        groups.append({name for p in net.ports for name in (p.pin, *p.names) if name is not None})
    merged: list[set[NodeId]] = []
    for ends in groups:
        for other in [each for each in merged if each & ends]:
            merged.remove(other)
            ends = ends | other
        if ends:
            merged.append(ends)
    return {frozenset(ends) for ends in merged}


def _drawn(found: Grid, glyph: Glyph) -> list[tuple[str | None, list[Cell]]]:
    """Return each part that *glyph* draws, with its cells: one line of a span, or every line.

    A spare core of a cable's capsule is no part that a row names (`parts_of`).
    """
    cells = [found.cells[at] for at in cells_of(glyph)]
    if glyph.parts:
        return [(part, [cells[line]]) for line, part in parts_of(glyph)]
    return [(glyph.part, cells)]


Hole = tuple[BuiltSheet, Grid, Glyph]

# How many glyphs `holes()` takes away from a drawing that Hypothesis composes under
# `make test-hypothesis`.
SAMPLE = 8


def _sampled(sheets: list[tuple[BuiltSheet, Grid]], sample: int) -> set[tuple[int, int]]:
    """Return the sheet number and the index of the *sample* glyphs of *sheets* that `holes()` takes away.

    They are the glyphs with the smallest SHA-256 hash of their sheet
    number, index, kind, text and cell. So `holes()` takes the same
    glyphs away from a drawing on every run, and other glyphs from
    another drawing.
    """

    def key(number: int, index: int, glyph: Glyph) -> bytes:
        text = f"{number} {index} {glyph.kind} {glyph.text} {glyph.track} {glyph.column}"
        return hashlib.sha256(text.encode()).digest()

    every = [
        (key(sheet.number, index, glyph), sheet.number, index)
        for sheet, found in sheets
        for index, glyph in enumerate(found.glyphs)
    ]
    return {(number, index) for _, number, index in sorted(every)[:sample]}


def fresh(after: Collection[Fault], before: Collection[Fault]) -> list[Fault]:
    """Return the faults of *after* that *before* does not have.

    A terminal that was drawn three times and is now drawn twice is no new
    fault, although the text and the place of the fault differ.
    """
    repeated = {f.ends for f in before if f.kind == "twice"}
    return [f for f in after if f not in before and not (f.kind == "twice" and f.ends in repeated)]


def holes(built: BuiltProject, sample: int | None = None) -> tuple[list[Hole], list[str]]:
    """Take each glyph of each ladder sheet of *built* away, and return what the check does not report.

    The first list holds each glyph that the check must miss and does
    not, with its sheet and the grid that it stands in. The second holds
    each name that the check does not miss, where the page joins the
    same pins and rails without it. Such a name has no line, or it
    stands beside another name that says the same.

    With *sample*, only that many glyphs of all the sheets are taken
    away, chosen by a hash of each glyph (`_sampled()`). The tests that
    Hypothesis runs under `make test-hypothesis` pass `SAMPLE`, because
    each of their drawings is new and one removal costs a check of the
    whole sheet. Under `make test` no test passes *sample*, so `holes()`
    takes every glyph away. The fixed sets of composed drawings and of
    returns call it on one drawing in 10 and one in 4.
    """
    found_holes: list[Hole] = []
    spare: list[str] = []
    sheets = [(sheet, grid(built, sheet)) for sheet in ladders(built)]
    chosen = None if sample is None else _sampled(sheets, sample)
    bars = Screws(built).bar_of
    for sheet, found in sheets:
        # A fault already on the sheet cannot tell us that a glyph is missing.
        before = set(check(found, built, sheet))
        for index, glyph in enumerate(found.glyphs):
            noted = {c for note in built.notes if note.tag == glyph.device for c in note.cores}
            if chosen is not None and (sheet.number, index) not in chosen:
                continue
            if glyph.spares and not parts_of(glyph) and noted.issuperset(glyph.spares):
                # The check asks for no line of a core with a note. `spares_once()` asks for the
                # text of the note.
                continue
            fewer = without(found, index)
            if fresh(check(fewer, built, sheet), before):
                continue
            pins = {port.pin for at in cells_of(glyph) for port in found.cells[at].ports}
            left = {bars.get(p.pin) for c in fewer.cells.values() for p in c.ports if p.pin}
            held = all(pin is not None and pin in bars and bars[pin] in left for pin in pins)
            if glyph.kind == "derived" and held:
                # Another terminal of the bar on the page holds each line of this one. The end of
                # a jumper bar asks for no symbol (`ferrule.grid.nets`), so the check can miss
                # this terminal when only a bar ends at it.
                continue
            # A name with no line joins nothing that a reader follows, such as the name that a
            # block starts at when its only row goes into a pin that a row above draws.
            lone = not any(found.cells[at].sides for at in cells_of(glyph))
            if glyph.kind in NAME_KINDS and (lone or joined(fewer) == joined(found)):
                spare.append(_hole_text((sheet, found, glyph)))
            else:
                found_holes.append((sheet, found, glyph))
    return found_holes, spare


def _hole_text(hole: Hole) -> str:
    sheet, _, glyph = hole
    return f"sheet {sheet.number}: {glyph.kind} {glyph.text} at track {glyph.track}"


def silent(built: BuiltProject, sample: int | None = None) -> tuple[list[str], list[str]]:
    """Return `holes()` with each glyph that the check must miss and does not as text."""
    found, spare = holes(built, sample)
    return [_hole_text(hole) for hole in found], spare


def erased(pages: Sequence[Grid], places: Collection[Place]) -> list[Grid]:
    """Return *pages* without the line at each end of *places*, as far as the next junction."""
    found = list(pages)
    for k, page in enumerate(pages):
        here = [(at, side) for index, at, side in places if index == k]
        cells = dict(page.cells)
        for at, side in here:
            cells[at] = replace(cells[at], sides=cells[at].sides.replace(side, ""))
        found[k] = replace(page, cells=_erased(cells, here))
    return found


def lost_lines(
    built: BuiltProject,
    pages_of: Callable[[BuiltSheet], Sequence[Grid]] | None = None,
    report: Callable[[Sequence[Grid], BuiltProject, BuiltSheet], bool | list[Fault]] = check_pages,
) -> list[str]:
    """Erase each stretch of line of *built*, and return each one that *report* misses.

    The function erases each stretch whole, and the line at each end of it.
    *pages_of* returns the pages of a sheet. Without it, a sheet is one
    page. *report* returns nothing for pages that it finds right. It can
    miss a line in the cases that `ferrule.grid.nets` lists as limits (`_limit()`).
    """
    out: list[str] = []
    drawing = drawing_sheets(built)
    for sheet in ladders(built):
        pages = pages_of(sheet) if pages_of is not None else (grid(built, sheet),)
        before = report(pages, built, sheet)
        assert before is not True
        known = set(before or [])
        wires = {
            wire.id: wire.drawn or (wire.start, wire.end)
            for wire in built.wires
            # The sheet does not ask for the links of a jumper bar.
            if sheet.number in drawing[wire.id] and wire.kind != "bar"
        }
        for line in stretches(pages):
            for places in {(place,) for place in line.ends} | {tuple(line.ends)}:
                after = report(erased(pages, places), built, sheet)
                if after is True or (after and any(f not in known for f in after)):
                    continue
                left = {p.pin for at, p in line.ends.items() if at not in places} - {None}
                if not all(
                    line.ends[place].pin in left or _limit(pages, line, place, wires, built.ties)
                    for place in places
                ):
                    ends = [str(p.pin or p.point) for p in line.ports]
                    out.append(f"sheet {sheet.number}: the line at {places} of {ends}")
    return out


def _limit(
    pages: Sequence[Grid],
    line: Stretch,
    place: Place,
    wires: Mapping[WireId, tuple[NodeId, NodeId]],
    ties: Sequence[tuple[NodeId, NodeId]],
) -> bool:
    """Say whether the check can miss the end *place* of *line* by a limit that `ferrule.grid.nets` states.

    *wires* holds the two ends of each wire that the sheet draws, and
    *ties* those of each mounting and cable.
    """
    port = line.ends[place]
    cell = pages[place[0]].cells[place[1]]
    # The arrow and the name of a page cut are a piece of the line, and no name of the point.
    ports = [
        p
        for page in pages
        for each in page.cells.values()
        if each.glyph is None or page.glyphs[each.glyph].kind not in CUT_KINDS
        for p in each.ports
    ]
    if port.pin is None:
        # Another name of the point, or a pin that the name gives, still stands for the name.
        return len([p for p in ports if p.pin is None and p.point == port.point]) > 1 or any(
            p.pin in port.names for p in ports if p.pin is not None
        )
    if len([p for p in ports if p.pin == port.pin]) > 1:
        return True
    others = [p for at, p in line.ends.items() if at != place]
    # The lines from the names that give the terminal can draw its wires too, when they lead to each
    # pin that the lost line leads to.
    owed = {p.pin for p in others if p.pin is not None}
    owed = owed or {pin for p in others for pin in p.names}
    led: set[NodeId] = set()
    for each in stretches(pages):
        if each != line and any(p.pin is None and port.pin in p.names for p in each.ports):
            led |= {p.pin for p in each.ports if p.pin is not None}
    if owed and owed <= led:
        return True
    for ends in (*wires.values(), *ties):
        if port.pin not in ends:
            continue
        far = ends[0] if ends[1] == port.pin else ends[1]
        # The wire that the row brings into a terminal runs at its W side, and no other does.
        into = wires.get(cell.w.wire) if cell.token == "screw" and cell.w is not None else None
        if into is not None and (ends == into) != (place[2] == "W"):
            continue
        if any(far == p.pin or far in p.names for p in others):
            return False
    return True


def problems(built: BuiltProject, removals: bool = True, sample: int | None = None) -> list[object]:
    """Return what the check and the rules find on every ladder sheet of *built*.

    The list holds what `unexpected()` and `flaws()` report, and each wire that
    a sheet draws and whose `BuiltWire.sheets` leave it out (`sheet_faults()`).
    With *removals*, it holds each glyph that the check must miss and does
    not, too, of the *sample* glyphs that `holes()` takes away. That part
    takes most of the time.
    """
    out: list[object] = []
    sheets: dict[int, Grid] = {}
    for sheet in ladders(built):
        found = sheets[sheet.number] = grid(built, sheet)
        out += unexpected([found], built, sheet)
        out += flaws(found, built, sheet)
    out += sheet_faults(built, sheets)
    out += spares_once(list(sheets.values()), built)
    out += premade_rules(list(sheets.values()), built)
    return out + silent(built, sample)[0] if removals else out


@pytest.fixture(scope="module")
def tumbler() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER))


SHAPES = {
    **shapes.generated(),
    **{name: shapes.drawing(rows) for name, rows in shapes.SHAPES.items()},
    **shapes.PINNED,
    **shapes.GROUND_ROWS,
    **shapes.WINDOWS,
    **shapes.JOINED_ROWS,
    **SHORTS,
    **FOUND,
}

SAMPLED_SHAPES = [
    pytest.param(name, id=name, marks=() if shapes.usual(name) else HYPOTHESIS)
    for name in sorted(SHAPES)
]
"""A case for each shape, for a test that samples the shapes.

The usual run takes each named shape and the generated ones of
`GENERATED_USUAL` in tests/test_shapes.py. Each other case has the
`hypothesis` mark, so `make test-hypothesis` runs it.
"""


def carries(name: str, lines: int) -> frozenset[str]:
    """Return the stubs that the symbol of the default style has a pin for."""
    return symbols.stubs(name, lines, STYLE)


def _one(rows: str) -> tuple[BuiltProject, Grid]:
    built = ferrule.build(shapes._record(shapes.drawing(rows)))
    (sheet,) = ladders(built)
    return built, grid(built, sheet)


# ── Tumbler and the pump ──────────────────────────────────────────────


def test_each_sheet_of_tumbler_draws_the_wires_of_the_build_and_no_other_line(tumbler):
    assert len(ladders(tumbler)) == 8
    assert problems(tumbler) == []


def test_each_sheet_of_the_pump_draws_the_wires_of_the_build_and_no_other_line():
    built = ferrule.build(ferrule.record(PUMP))
    assert ladders(built)
    assert problems(built) == []


def test_each_wire_of_tumbler_and_the_pump_lists_each_sheet_that_draws_it(tumbler):
    # `problems()` holds every drawing to this. Tumbler draws R5-8:11>TB4:1 on the sheet of the
    # row that the CALL_HEAT name leaves, and the build asks for TB2:9>R5-8:1 by a `.pin()`
    # alone, at the Return pin of a load on the PLC Outputs sheet.
    pump = ferrule.build(ferrule.record(PUMP))
    for built in (tumbler, pump):
        sheets = {sheet.number: grid(built, sheet) for sheet in ladders(built)}
        assert sheet_faults(built, sheets) == []
    wires = {str(wire.id): wire.sheets for wire in tumbler.wires}
    assert wires["R5-8:11>TB4:1"] == (7, 9)
    assert wires["R5-8:12>cbl2:3"] == (7, 8)
    assert wires["cbl2:3>TB5:4"] == (8,)
    assert wires["TB2:9>R5-8:1"] == (5,)
    assert wires["T1:24v-3>24vac-B"] == (2,)
    # The check of each page asks for each wire that lists its sheet: `problems()`.
    assert problems(tumbler, removals=False) == []


def test_a_sheet_that_draws_a_wire_left_off_its_places_is_found(tumbler):
    # `sheet_faults()` stamps every wire again, since the stamper runs only the wires that list
    # the sheet. A row of Burner Loop draws R5-8:11>TB4:1, so with that row taken off the wire's
    # places, the sheet draws a line that no wire of it runs along.
    wires = []
    for wire in tumbler.wires:
        if str(wire.id) == "R5-8:11>TB4:1":
            a, b = ([p for p in end if p.sheet != 9] for end in wire.places)
            wire = replace(wire, places=(tuple(a), tuple(b)))
        wires.append(wire)
    cut = replace(tumbler, wires=wires)
    assert [w.sheets for w in cut.wires if str(w.id) == "R5-8:11>TB4:1"] == [(7,)]
    sheets = {sheet.number: grid(cut, sheet) for sheet in ladders(cut)}
    assert sheet_faults(cut, sheets) == ["sheet 9 draws R5-8:11>TB4:1, which lists [7]"]


def test_each_open_side_of_tumbler_and_the_pump_is_one_link(tumbler):
    # `flaws()` holds every drawing to this.
    pump = ferrule.build(ferrule.record(PUMP))
    for built in (tumbler, pump):
        assert [link_faults(grid(built, sheet)) for sheet in ladders(built)] == [[]] * len(
            ladders(built)
        )


def test_the_stamps_check_reports_each_wire_of_tumbler_taken_off_its_links(tumbler):
    def without(link: Link | None, wire: WireId) -> Link | None:
        return None if link is None else Link(link.point, tuple(w for w in link.wires if w != wire))

    # The names of a point join the two ends of a jumper bar, so the check asks for no line there.
    bars = {wire.id for wire in tumbler.wires if wire.kind == "bar"}
    for sheet in ladders(tumbler):
        found = grid(tumbler, sheet)
        for wire in sorted(w for w, n in found.runs.items() if n and w not in bars):
            cells = {
                at: replace(cell, east=without(cell.east, wire), south=without(cell.south, wire))
                for at, cell in found.cells.items()
            }
            assert leg_faults(replace(found, cells=cells), tumbler), (sheet.number, wire)


def _off_its_links(found: Grid, wire: WireId) -> Grid:
    """Return *found* with *wire* taken off every link."""

    def without(link: Link | None) -> Link | None:
        return None if link is None else Link(link.point, tuple(w for w in link.wires if w != wire))

    cells = {
        at: replace(cell, east=without(cell.east), south=without(cell.south))
        for at, cell in found.cells.items()
    }
    return replace(found, cells=cells)


def _missed(built: BuiltProject) -> list[tuple[str, WireId]]:
    """Return each page and wire whose removal from the links of the page the stamps checks miss.

    Each sheet counts as a page too. A page is held by `leg_faults()` with
    its sheet, and by `count_faults()` with the other pages of its sheet.
    A bar of a bank is left out: where no line joins two terminals, the
    names of their point do, so its links are not asked for. The nets
    check asks what feeds each terminal instead.
    """
    bars = {wire.id for wire in built.wires if wire.kind == "bar"}
    pages = package(built).pages
    out: list[tuple[str, WireId]] = []
    for sheet in ladders(built):
        whole = composed(built, sheet, STYLE)
        grids = [page.placed.grid for page in pages if page.number == sheet.number]
        for found in [whole, *grids]:
            stamped = {
                w
                for c in found.cells.values()
                for link in (c.east, c.south)
                if link
                for w in link.wires
            }
            for wire in sorted(stamped - bars):
                off = _off_its_links(found, wire)
                if found is whole:
                    caught = bool(leg_faults(off, built))
                else:
                    rest = [off if each is found else each for each in grids]
                    caught = bool(leg_faults(off, built, whole) or count_faults(rest, whole))
                if not caught:
                    out.append(("whole" if found is whole else found.label, wire))
    return out


@pytest.mark.parametrize(
    "text",
    [
        *ORDERS["a block from a pin of a relay module"],
        ORACLE["a pin of a PLC that two sheets share, with a terminal into it"],
        ORACLE["twenty-one loads from a bank, cut onto a second page"],
    ],
)
def test_the_stamps_checks_report_each_wire_taken_off_the_links_of_a_page(text: str) -> None:
    built = ferrule.build(shapes._record(text))
    assert _missed(built) == []


def test_the_stamps_check_reports_r5_13_of_the_relay_module_taken_off_its_links() -> None:
    # The W side of R5:13 brings in another wire. Only a screw's W side takes one wire alone.
    built = ferrule.build(shapes._record(ORDERS["a block from a pin of a relay module"][0]))
    sheet = next(s for s in built.sheets if s.number == 2)
    found = grid(built, sheet)
    wire = wire_id_of(built, "R1:A1>R5:13")
    assert found.runs[wire] > 0
    assert leg_faults(_off_its_links(found, wire), built)


def test_a_page_whose_wire_runs_to_a_cut_toward_a_shared_pin_checks_clean() -> None:
    built = ferrule.build(
        shapes._record(ORACLE["a wire from a terminal to a shared pin of a PLC on the next page"])
    )
    sheet = next(s for s in built.sheets if s.number == 2)
    whole = composed(built, sheet, STYLE)
    pages = [page for page in package(built).pages if page.number == 2]
    assert "2.1" in [page.label for page in pages]
    assert [leg_faults(page.placed.grid, built, whole) for page in pages] == [[]] * len(pages)


def beside(page: Grid, pin: NodeId, other: NodeId) -> tuple[Grid, tuple[int, int]]:
    """Return *page* with a terminal symbol for *other* in the first free cell, and that cell.

    The symbol copies the glyph and the cell of *pin*, with no line, no
    point and no wire.
    """
    (cell,) = [c for c in page.cells.values() if c.w is not None and c.w.pin == pin]
    assert cell.glyph is not None
    free = next(
        (track, column)
        for track in range(len(page.tracks))
        for column in range(page.columns)
        if (track, column) not in page.cells
    )
    glyph = replace(page.glyphs[cell.glyph], track=free[0], column=free[1])
    copy = replace(cell, sides="", glyph=len(page.glyphs), w=Port(other, None))
    return replace(page, glyphs=(*page.glyphs, glyph), cells={**page.cells, free: copy}), free


def test_a_terminal_symbol_that_the_build_did_not_place_on_the_sheet_is_unplaced(tumbler):
    """A symbol for TB4-4 on sheet 8 is a terminal that only the wires of sheet 9 end at.

    No line runs to it, so the lines of the page are still true.
    """
    sheet = next(s for s in tumbler.sheets if s.number == 8)
    page = grid(tumbler, sheet)
    other = TerminalId("TB4", "4")
    drawing = drawing_sheets(tumbler)
    wires = [wire for wire in tumbler.wires if other in (wire.start, wire.end)]
    assert {sheets for wire in wires for sheets in drawing[wire.id]} == {9}
    wrong, at = beside(page, TerminalId("TB5", "1"), other)
    assert check(wrong, tumbler, sheet) == [Fault("unplaced", "TB4:4", at, page.label)]


def test_a_second_symbol_on_a_later_page_repeats_the_terminal_even_without_a_wire() -> None:
    text = ORACLE["twenty-one loads from a bank, cut onto a second page"]
    built = ferrule.build(shapes._record(text))
    (sheet,) = ladders(built)
    pages = [p.placed.grid for p in package(built).pages if p.number == sheet.number]
    assert len(pages) > 1
    assert check_pages(pages, built, sheet) == []

    def terminal(page: Grid) -> TerminalId:
        return next(
            p.pin
            for cell in page.cells.values()
            for p in cell.ports
            if isinstance(p.pin, TerminalId)
        )

    # The feed and the first row draw TB:1 already, each once.
    pin = terminal(pages[0])
    pages[-1], at = beside(pages[-1], terminal(pages[-1]), pin)
    assert check_pages(pages, built, sheet) == [
        Fault("undrawn", f"what feeds {pin}", at, pages[-1].label),
        Fault("twice", f"{pin} drawn 3 times", at, pages[-1].label),
    ]


def test_a_port_must_list_its_wire_even_when_the_line_is_whole() -> None:
    built, found = _one("    with power(P, ret=N1): load(R1)\n")
    (sheet,) = ladders(built)
    ((at, cell),) = [
        (at, c) for at, c in found.cells.items() if c.w and c.w.pin == PinId("R1", "A1")
    ]
    assert cell.w and cell.w.wire in cell.w.wires
    bare = replace(cell, w=replace(cell.w, wires=()))
    wrong = replace(found, cells={**found.cells, at: bare})
    assert check(wrong, built, sheet) == [
        Fault("unlisted", "P>R1:A1 into R1:A1", at, found.label, ends=(PinId("R1", "A1"),))
    ]


def test_no_net_of_a_sheet_holds_two_points(tumbler):
    for sheet in ladders(tumbler):
        assert all(len(net.points) <= 1 for net in nets(grid(tumbler, sheet)))


def test_each_motor_of_tumbler_has_a_stub_for_its_earth_pin(tumbler):
    found = grid(tumbler, next(s for s in tumbler.sheets if s.number == 2))
    stubs = {
        (found.glyphs[s.glyph].text, s.name, tuple(str(p.pin) for p in s.pins)) for s in found.stubs
    }
    assert stubs == {("MTR1", "earth", ("MTR1:E",)), ("MTR2", "earth", ("MTR2:E",))}


def test_one_symbol_fewer_of_a_repeated_terminal_is_no_new_fault() -> None:
    three = Fault("twice", "TB:1 drawn 3 times", (1, 2), "2", ends=(TerminalId("TB", "1"),))
    two = Fault("twice", "TB:1 drawn 2 times", (3, 2), "2", ends=(TerminalId("TB", "1"),))
    other = Fault("twice", "TB:2 drawn 2 times", (3, 2), "2", ends=(TerminalId("TB", "2"),))
    assert fresh([two], [three]) == []
    assert fresh([two, other], [three]) == [other]


# ── The check is sound ────────────────────────────────────────────────


def _mutations_are_reported(built: BuiltProject, style: Style = STYLE) -> None:
    for sheet in ladders(built):
        found = composed(built, sheet, style)
        assert check(found, built, sheet) == []

        for at, cell in found.cells.items():
            # A line into a part from above or below, and a W port that loses its wire or
            # carries another one.
            changed: list[Cell] = []
            if cell.token == "part":
                changed += [
                    replace(cell, sides="".join(s for s in SIDES if s in cell.sides + side))
                    for side in "NS"
                ]
            if cell.w is not None and cell.w.wire is not None:
                other_wire = WireId(PinId("X", "1"), PinId("Y", "1"))
                changed += [replace(cell, w=replace(cell.w, wire=w)) for w in (None, other_wire)]
            for other in changed:
                more = {**found.cells, at: other}
                assert check(replace(found, cells=more), built, sheet), (at, other)
            if cell.token != "wire":
                continue
            fewer = {k: v for k, v in found.cells.items() if k != at}
            assert check(replace(found, cells=fewer), built, sheet), at
            for side in SIDES:
                if side not in cell.sides:
                    sides = "".join(s for s in SIDES if s in cell.sides or s == side)
                    more = {**found.cells, at: replace(cell, sides=sides)}
                    assert check(replace(found, cells=more), built, sheet), (at, side)
        for i, stub in enumerate(found.stubs):
            fewer_stubs = found.stubs[:i] + found.stubs[i + 1 :]
            assert check(replace(found, stubs=fewer_stubs), built, sheet), stub


def test_the_check_reports_every_wire_cell_taken_away_and_every_side_opened(tumbler):
    _mutations_are_reported(tumbler)


# Probe drawings whose grids have a lane beside a cell, a derived screw or a name at a return.
MUTATED = (
    probes.EVERY_KIND,
    "screws, a return to another load under a bank",
    "return on a terminal",
)


@pytest.mark.parametrize("name", MUTATED)
def test_the_check_reports_every_mutation_of_a_probe(tmp_path: Path, name: str) -> None:
    _mutations_are_reported(build_text(tmp_path, probes.SOURCES[name], "panel.py")[1])


def test_the_check_reports_a_load_that_the_page_leaves_out() -> None:
    built, found = _one(
        "    with power(P, ret=N1):\n        with wire(LS4.no):\n            load(R5)\n"
        "            load(R6)\n"
    )
    (sheet,) = ladders(built)
    (index,) = [i for i, g in enumerate(found.glyphs) if g.text == "R6"]
    kinds = {(f.kind, f.text) for f in check(without(found, index), built, sheet)}
    assert {("undrawn", "R6:A1"), ("undrawn", "R6:A2"), ("undrawn", "R6.coil")} <= kinds


TWO_L1 = """from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
(A,) = Rail.supply("L1")
(B,) = Rail.supply("L1")
(N,) = Rail.supply("N")
with MAIN:
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("S"):
    with power(A, ret=N): load(R1)
    with power(B, ret=N): load(R2)
"""


def test_the_check_reports_the_row_of_the_second_of_two_rails_with_one_name() -> None:
    # The build reports duplicate-tag, and keeps R1:A1 and R2:A1 on two points. The page
    # draws both rows from one rail L1, so it puts R2:A1 on the point of R1:A1, and the
    # wire from L1 to R2:A1 is drawn on no page. Neither point takes L1 as its id, so the
    # check tells the two points apart.
    built = ferrule.build(shapes._record(TWO_L1))
    assert "duplicate-tag" in {f.code for f in built.findings}
    (sheet,) = ladders(built)
    grids = [page.placed.grid for page in package(built).pages if page.number == sheet.number]
    assert check_pages(grids, built, sheet) == [
        Fault("unlisted", "L1>R2:A1 into R2:A1", (3, 1), "2", ends=(PinId("R2", "A1"),)),
        Fault("undrawn", "the line of L1>R2:A1 at R2:A1", (3, 1), "2"),
        Fault("undrawn", "L1>R2:A1", (3, 1), "2"),
    ]


NAME_OF_A_SHEET = """from ferrule import *
from ferrule.hardware.generic import *
P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R0 = ControlRelay("R0").spare("contact")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    TB = Strip("TB", T=Terminals(1, wires=4))
with Sheet("A"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R0)
with Sheet("B"):
    with power(X1, ret=N1):
        with wire(TB[1]) as Z1: load(R1)
    with power(Z1, ret=N1): load(R2)
"""


def test_a_name_after_a_terminal_does_not_stand_for_the_name_that_feeds_it() -> None:
    """Z1 and X1 are one point, and TB:1 is between them."""
    built = ferrule.build(shapes._record(NAME_OF_A_SHEET))
    sheet = ladders(built)[1]
    found = grid(built, sheet)
    (index,) = [i for i, g in enumerate(found.glyphs) if g.kind == "arrow"]
    texts = [f.text for f in check(without(found, index), built, sheet)]
    assert "LS1:14>TB:1" in texts


FROM_OUTPUT = """from ferrule import *
from ferrule.hardware.generic import *
P, N, N1 = Rail.supply("P", "N", "N1")
PE = Rail.earth("PE")
with Location("Main"):
    PS1 = PowerSupply("PS1").pin(Earth, PE)
    R1 = ControlRelay("R1").spare("contact")
DC = PS1.pos("24vdc")
with Sheet("S"):
    with power(P, N): load(PS1)
    with power(DC, ret=N1): load(R1)
"""


def test_a_block_from_a_supply_output_asks_for_the_output_or_the_name_of_its_rail() -> None:
    built = ferrule.build(shapes._record(FROM_OUTPUT))
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    (index,) = [
        i for i, g in enumerate(found.glyphs) if g.kind == "rail" and "24vdc" in (g.text or "")
    ]
    texts = [f.text for f in check(without(found, index), built, sheet)]
    assert any(text.startswith("the name of the rail of PS1:") for text in texts), texts


OVERLOAD = """from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    OL1 = Overload("OL1").spare("95", "96", "97", "98")
    C1 = Contactor("C1").mount(OL1).spare("A1", "A2")
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(C1, OL1): load(MTR1)
"""


def test_the_check_reports_a_missing_line_of_a_mounting() -> None:
    """No wire joins C1 to the overload that is mounted on it."""
    built = ferrule.build(shapes._record(OVERLOAD))
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    assert check(found, built, sheet) == []
    faults = check(without_line(found, "OL1:1L1", "W"), built, sheet)
    assert "the line between C1:2T1 and OL1:1L1" in [f.text for f in faults]


ONE_MOUNTED = """from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    OL1 = Overload("OL1").spare("95", "96", "97", "98")
    C1 = Contactor("C1").mount(OL1).spare("A1", "A2")
    C2 = Contactor("C2").spare("A1", "A2")
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(C1): feed(OL1.poles)
    with power(L3, L2, L1):
        with wire(C2): feed(OL1.poles)
    with power(OL1.poles): load(MTR1)
"""
SECOND_THROW = """from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Load
class FormC(Device):
    coil = Load("A1", Return("A2"), default=True)
    contact = Contact(no=("11", "14"), nc=("11", "12"))
P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    K1 = FormC("K1")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("S"):
    with power(P, ret=N1): load(K1.coil)
    with power(P): feed(K1.contact.no)
    with power(K1.contact.no, ret=N1): load(R1)
    with power(K1.contact.nc, ret=N1): load(R2)
"""


@pytest.mark.parametrize("text", [ONE_MOUNTED, SECOND_THROW])
def test_a_pin_can_be_drawn_again_with_no_wire_into_it(text: str) -> None:
    """A wire ends at the pin in one row, and the other row draws a mounting or starts at the pin."""
    built = ferrule.build(shapes._record(text))
    assert not [f for f in built.findings if f.level == "error"]
    (sheet,) = ladders(built)
    assert check(grid(built, sheet), built, sheet) == []


def test_the_check_reports_a_port_that_does_not_name_the_wire_of_its_line() -> None:
    built = ferrule.build(shapes._record(SECOND_THROW))
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    ((at, cell),) = [
        (at, c) for at, c in found.cells.items() if c.w is not None and str(c.w.wire) == "P>K1:11"
    ]
    assert cell.w is not None
    cells = {**found.cells, at: replace(cell, w=replace(cell.w, wire=None))}
    texts = [f.text for f in check(replace(found, cells=cells), built, sheet)]
    assert "no wire into K1:11" in texts


def test_a_name_beside_a_name_that_says_the_same_is_spare() -> None:
    # `Or(X2, X3)` puts both names on one point. The page joins the same pins with one of them.
    built, _ = _one(
        "    with power(P, ret=N1):\n        with wire(LS1.no) as X2: load(R1)\n"
        "    with power(P, ret=N1):\n        with wire(LS2.no) as X3: load(R2)\n"
        "    with power(P, ret=N1):\n        with wire(Or(X2, X3)): load(R3)\n"
    )
    holes, spare = silent(built)
    assert holes == []
    # The three blocks share one rail P, and the rows of the first two hang on it.
    assert [text.split(" at ")[0] for text in spare] == [
        "sheet 2: point X2",
        "sheet 2: point X3",
    ]


# ── A block or a line starts at the cell of its pin, wherever the cell stands ──


def turned(text: str) -> str | None:
    """Return the drawing *text* with the blocks of its sheet in reverse order, or None.

    The value is None when the text has more than one sheet, fewer than
    two blocks, or a line in the sheet that is in no block.
    """
    lines = text.splitlines(keepends=True)
    sheets = [i for i, line in enumerate(lines) if line.startswith("with Sheet(")]
    if len(sheets) != 1:
        return None
    blocks: list[list[str]] = []
    for line in lines[sheets[0] + 1 :]:
        if line.startswith("    with power("):
            blocks.append([line])
        elif blocks and (line.startswith("     ") or not line.strip()):
            blocks[-1].append(line)
        elif line.strip():
            return None
    if len(blocks) < 2:
        return None
    return "".join(lines[: sheets[0] + 1]) + "".join(line for b in reversed(blocks) for line in b)


def shown(found: Grid) -> tuple[Counter[object], set[frozenset[NodeId]]]:
    """Return what *found* draws and joins, with no track, no column and no wire number.

    A glyph of a pin counts by its symbol, its text and its pins. A
    block's own drawing of a screw and a line's drawing of it count the
    same. A name counts by its kind and its lines, because the number
    in its text follows the order of the rows. The capsule of a cable counts
    by its cores, because only rows that follow each other share a capsule.
    """
    glyphs: Counter[object] = Counter()
    for glyph in found.glyphs:
        if glyph.kind in NAME_KINDS:
            glyphs[glyph.kind, glyph.lines] += 1
        elif glyph.symbol in CAPSULES:
            for core, pin in zip(glyph.parts, glyph.pins, strict=True):
                glyphs[glyph.symbol, glyph.text, core, pin] += 1
        else:
            glyphs[glyph.symbol, glyph.text, glyph.pins, glyph.nc] += 1
    return glyphs, joined(found)


def _wires(built: BuiltProject) -> list[tuple[tuple[NodeId, NodeId], int | None]]:
    return sorted((wire.drawn or (wire.start, wire.end), wire.sheet) for wire in built.wires)


def _same_in_both_orders(first: BuiltProject, second: BuiltProject) -> None:
    # The build does not depend on the order of the blocks here, so the grid must not either.
    assert _wires(first) == _wires(second)
    assert sorted(f.code for f in first.findings) == sorted(f.code for f in second.findings)
    (one,), (other,) = ladders(first), ladders(second)
    assert problems(second, removals=False) == []
    assert shown(grid(first, one)) == shown(grid(second, other))


@pytest.mark.parametrize("name", sorted(ORDERS))
def test_a_block_that_starts_at_a_pin_of_a_row_draws_the_same_above_and_below_it(
    tmp_path: Path, name: str
) -> None:
    first, second = (
        build_text(tmp_path, text, f"panel{i}.py")[1] for i, text in enumerate(ORDERS[name])
    )
    _same_in_both_orders(first, second)
    for built in (first, second):
        (sheet,) = ladders(built)
        found = grid(built, sheet)
        assert flaws(found, built, sheet) == []
        assert not [g for g in found.glyphs if g.kind in ("source", "derived")]


# Drawings whose stamps come from several meetings of one wire, or from the names of a point:
# the drawings that Hypothesis found, the rings and the orders, the probes, and Tumbler and
# the pump.
_RESTAMPED = {
    **{f"probe {name}": probes.SOURCES[name] for name in sorted(set(probes.TEXTS) - {"ODD"})},
    **FOUND,
    **SHORTS,
    **RINGS,
    **{f"{name}, {i}": text for name, texts in ORDERS.items() for i, text in enumerate(texts)},
}
_EXAMPLES = {"tumbler": TUMBLER, "pump": PUMP}


@pytest.mark.parametrize("name", sorted({*_RESTAMPED, *_EXAMPLES}))
def test_the_stamps_do_not_depend_on_the_order_in_which_compose_sets_the_links(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """Setting the same links in another order stamps each link with the same wires.

    The test notes the pen of each sheet and what the stamper is given,
    and then draws the pen's lines again in shuffled orders, each line
    either way round, on a new pen with the same glyphs. Its cells and
    their stamps must be the same.
    """
    pens: list[tuple[Pen, int]] = []
    noted_texts: list[tuple[Callable[[int], str], Set[NodeId]]] = []
    finish, stamped = Pen.finish, compose.stamp

    def noted(self: Pen, columns: int) -> Finished:
        pens.append((self, columns))
        return finish(self, columns)

    def texts(
        built: BuiltProject,
        cells: Mapping[tuple[int, int], Cell],
        text: Callable[[int], str],
        number: int | None,
        elsewhere: Set[NodeId],
    ) -> tuple[dict[tuple[int, int], Cell], dict[WireId, int]]:
        noted_texts.append((text, elsewhere))
        return stamped(built, cells, text, number, elsewhere)

    monkeypatch.setattr(Pen, "finish", noted)
    monkeypatch.setattr(compose, "stamp", texts)
    path = _EXAMPLES.get(name)
    recorded = ferrule.record(path) if path else shapes._record(_RESTAMPED[name])
    built = ferrule.build(recorded)
    for number, sheet in enumerate(ladders(built)):
        pens.clear()
        noted_texts.clear()
        grid(built, sheet)
        pen, columns = pens[-1]
        text, elsewhere = noted_texts[-1]
        first = stamped(built, finish(pen, columns).cells, text, sheet.number, elsewhere)
        rng = random.Random(number)
        for _ in range(5):
            lines = list(pen.lines)
            rng.shuffle(lines)
            again = Pen(glyphs=dict(pen.glyphs))
            for line in lines:
                ends = [(line.track, line.column), (line.track2, line.column2)]
                if rng.random() < 0.5:
                    ends.reverse()
                (t, c), (t2, c2) = ends
                if t == t2:
                    again.along(t, c, c2, line.point)
                else:
                    again.across(c, t, t2, line.point)
            cells = finish(again, columns).cells
            assert stamped(built, cells, text, sheet.number, elsewhere) == first


def test_a_block_above_the_row_that_draws_its_pin_runs_from_the_cell_of_that_pin(
    tmp_path: Path,
) -> None:
    built = build_text(tmp_path, ORDERS["a block from a pin of a relay module"][0], "panel.py")[1]
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    (at,) = [
        at for at, c in found.cells.items() if any(p.pin == PinId("R5", "14") for p in c.ports)
    ]
    (coil,) = [
        at for at, c in found.cells.items() if any(p.pin == PinId("R1", "A1") for p in c.ports)
    ]
    # The block stands above the row, so its line runs up from the cell and then right.
    assert coil[0] < at[0]
    assert any({"R5:14", "R1:A1"} <= {str(p.pin) for p in net.ports} for net in nets(found))


# The shapes with two blocks or more and no `as` name. A block that starts from a name must
# stand after the row that names it, so those shapes have one order only. Four drawings are left
# out: a bank feeds two of their blocks, and it gives out its terminals in the order of the file.
_BANKED = {
    "rows from a bank",
    "rows from a bank through a window alone",
    "branches from a bank",
    "two loads from a bank",
}
# Rows go on from the terminals where the rows above them end (`ferrule.grid.joined`). Above
# those rows, they start at the names of the terminals, as `tests/test_joined.py` checks.
_ONWARD = {name for name, text in shapes.JOINED_ROWS.items() if "with power(TB[" in text}
TURNED = {
    name: other
    for name, text in SHAPES.items()
    if name not in _BANKED | _ONWARD and " as " not in text and (other := turned(text)) is not None
}


def test_many_shapes_have_their_blocks_in_reverse_order() -> None:
    assert len(TURNED) > 150


@pytest.mark.parametrize("name", sorted(TURNED))
def test_the_shape_draws_the_same_with_its_blocks_in_reverse_order(name: str) -> None:
    first = ferrule.build(shapes._record(SHAPES[name]))
    second = ferrule.build(shapes._record(TURNED[name]))
    _same_in_both_orders(first, second)


@pytest.mark.parametrize("name", sorted(RINGS))
def test_a_line_from_a_pin_of_a_header_to_its_right_starts_at_a_name(
    tmp_path: Path, name: str
) -> None:
    # The header would move right on every walk, so `grid()` gives the pin a name.
    built = build_text(tmp_path, RINGS[name], "panel.py")[1]
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    assert ("rail", "TB-1") in {(g.kind, g.text) for g in found.glyphs}
    assert not [g for g in found.glyphs if g.kind in ("source", "derived")]
    assert problems(built) == []


# ── Every drawing of the shape tests and of the probes ────────────────


# The usual run takes each glyph away on the drawings of `REMOVALS`: the drawings that
# Hypothesis found, the ground rows, the rows through a sensor, the rows that end at one
# place, and one of the other shapes in 12. Tumbler, the pump, the probes and those rows have
# each kind of glyph, and their tests take each glyph away too.
# `make test-hypothesis` does it on every shape.
_ALWAYS = {*SHORTS, *FOUND, *shapes.GROUND_ROWS, *shapes.WINDOWS, *shapes.JOINED_ROWS}
REMOVALS = {*_ALWAYS, *sorted(set(SHAPES) - _ALWAYS)[::12]}


# The usual run composes each shape that `SAMPLED_SHAPES` takes and each shape of `REMOVALS`.
@pytest.mark.parametrize(
    "name",
    [
        pytest.param(name, marks=() if shapes.usual(name) or name in REMOVALS else HYPOTHESIS)
        for name in sorted(SHAPES)
    ],
)
def test_the_shape_composes_to_a_grid_that_checks_clean(name: str) -> None:
    built = ferrule.build(shapes._record(SHAPES[name]))
    assert problems(built, removals=name in REMOVALS) == []


@pytest.mark.parametrize("name", sorted(OVERLAPS))
def test_a_level_step_that_two_lines_draw_checks_clean(name: str) -> None:
    built = ferrule.build(shapes._record(OVERLAPS[name]))
    assert problems(built) == []


@pytest.mark.hypothesis
@pytest.mark.parametrize("name", sorted(set(SHAPES) - REMOVALS))
def test_the_check_misses_each_glyph_of_the_shape(name: str) -> None:
    assert silent(ferrule.build(shapes._record(SHAPES[name])))[0] == []


@pytest.mark.parametrize(
    "name",
    [
        # The drawing "name267" has the most lines of REMOVALS and takes 20 seconds alone.
        pytest.param(name, marks=() if name in REMOVALS - {"name267"} else HYPOTHESIS)
        for name in sorted(SHAPES)
    ],
)
def test_the_check_reports_each_lost_line_of_the_shape(name: str) -> None:
    assert lost_lines(ferrule.build(shapes._record(SHAPES[name]))) == []


def test_the_check_reports_each_lost_line_of_tumbler_and_the_pump(tumbler) -> None:
    assert lost_lines(tumbler) == []
    assert lost_lines(ferrule.build(ferrule.record(PUMP))) == []


def test_the_usual_run_takes_a_glyph_of_each_kind_away(tumbler, tmp_path: Path) -> None:
    builds = [tumbler, ferrule.build(ferrule.record(PUMP))]
    builds += [build_text(tmp_path, probes.SOURCES[name], "panel.py")[1] for name in PROBES]
    rows = shapes.GROUND_ROWS | shapes.WINDOWS
    builds += [ferrule.build(shapes._record(text)) for text in rows.values()]
    kinds = {g.kind for b in builds for sheet in ladders(b) for g in grid(b, sheet).glyphs}
    # A cut adds the other two kinds, and `tests/test_cut.py` takes those away.
    assert kinds == set(get_args(GlyphKind)) - CUT_KINDS


# The probe "ODD" writes a symbol that no set lists, and its file has no sheet.
PROBES = sorted(set(probes.TEXTS) - {"ODD"})


@pytest.mark.parametrize("name", PROBES)
def test_the_probe_composes_to_a_grid_that_checks_clean(tmp_path: Path, name: str) -> None:
    built = build_text(tmp_path, probes.SOURCES[name], "panel.py")[1]
    assert ladders(built)
    assert problems(built) == []


@pytest.mark.parametrize("name", PROBES)
def test_the_check_reports_each_lost_line_of_the_probe(tmp_path: Path, name: str) -> None:
    assert lost_lines(build_text(tmp_path, probes.SOURCES[name], "panel.py")[1]) == []


def _named_instead(found: Grid, pin: str) -> Grid:
    """Return *found* with the one cell that draws *pin* turned into a bare name of its point.

    The cell of a load that draws its outputs stays as it is.
    """
    ((at, cell),) = [
        (at, cell)
        for at, cell in found.cells.items()
        if cell.token in ("screw", "part") and pin in {str(p.pin) for p in cell.ports}
        if cell.glyph is None or found.glyphs[cell.glyph].kind != "end"
    ]
    port = next(p for p in cell.ports if str(p.pin) == pin)
    return replace(
        found,
        cells={**found.cells, at: replace(cell, token="name", w=Port(None, port.point), e=None)},
    )


@pytest.mark.parametrize(
    ("name", "pin"),
    [
        ("supply output", "T1:X1"),
        ("rows from both minus screws of a supply", "PS1:+"),
    ],
)
def test_the_pin_that_a_block_starts_from_is_asked_for_though_wires_leave_it(
    tmp_path: Path, name: str, pin: str
) -> None:
    # A name of the point would hold the wires that leave the pin, so only the start of the
    # block asks for the pin itself.
    built = build_text(tmp_path, probes.SOURCES[f"screws, {name}"], "panel.py")[1]
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    assert pin in [f.text for f in check(_named_instead(found, pin), built, sheet)]


def test_the_probe_that_is_left_out_has_no_ladder_sheet(tmp_path: Path) -> None:
    assert not ladders(build_text(tmp_path, probes.SOURCES["ODD"], "panel.py")[1])


def _printed(found: Grid) -> set[str]:
    """Return each text that a sheet prints for a screw or a name of *found*.

    A name prints its text, and the parts of the text between " / " and
    ", " are texts too. A cell prints its pin as `TB-4` on a strip or a
    cable and as `R1 A2` on a device.
    """
    out: set[str] = set()
    for glyph in found.glyphs:
        if glyph.kind in NAME_KINDS:
            out.add(glyph.text)
            out.update(part for each in glyph.text.split(" / ") for part in each.split(", "))
    for cell in found.cells.values():
        for port in cell.ports:
            match port.pin:
                case TerminalId(tag, name) | BankId(tag, name) | CoreId(tag, name):
                    out.add(f"{tag}-{name}")
                case PinId(tag, name):
                    out.add(f"{tag} {name}")
                case _:
                    pass
    return out


@pytest.mark.parametrize("name", sorted(probes.SHOWN))
def test_the_grid_prints_each_text_that_the_probe_shows_for_a_screw(
    tmp_path: Path, name: str
) -> None:
    built = build_text(tmp_path, probes.SOURCES[name], "panel.py")[1]
    printed = set().union(*(_printed(grid(built, sheet)) for sheet in ladders(built)))
    assert set(probes.SHOWN[name][1]) <= printed


# ── The rules of a grid ───────────────────────────────────────────────


def test_a_contact_named_twice_draws_twice() -> None:
    built, found = _one(
        "    with power(P, ret=N1):\n        with wire(Or(LS1.no, LS1.no)): load(R1)\n"
    )
    assert [g.text for g in found.glyphs].count("LS1") == 2
    (sheet,) = ladders(built)
    assert [(f.kind, f.text) for f in check(found, built, sheet)] == [
        ("repeated", "P>LS1:13 into LS1:13")
    ]
    assert flaws(found, built, sheet) == []


_EXACT = {
    **OVERLAPS,
    **REWRITES,
    **FOUND,
    "a wire that the build names at two places, seed 529": shapes.PINNED[
        "a wire that the build names at two places, seed 529"
    ],
}


def _ways(text: str) -> dict[str, list[stamp._Ways]]:
    """Return the ways of each wire on each ladder sheet of the drawing *text*, by the text of the wire's id."""
    built = ferrule.build(shapes._record(text))
    found: dict[str, list[stamp._Ways]] = {}
    for sheet in ladders(built):
        found_grid = grid(built, sheet)
        texts = [glyph.text for glyph in found_grid.glyphs]
        page = stamp._Sheet(found_grid.cells, texts.__getitem__)
        for wire in built.wires:
            found.setdefault(str(wire.id), []).append(stamp._Ways(page, wire))
    return found


@pytest.mark.parametrize("name", sorted(_EXACT))
def test_the_stamper_finds_the_way_that_the_slowest_search_finds(name: str) -> None:
    """The stamper takes a run of links in one step. A search of one link at a time agrees."""
    for wire, ways in _ways(_EXACT[name]).items():
        for each in ways:
            assert links_of(each) == exact_way(each), wire


@pytest.mark.parametrize(
    ("name", "wire", "links"),
    [
        (
            "an And of a name over an Or of an Or, a name and an Or, into a block of a name",
            "LS4:14>LS5:14",
            19,
        ),
        ("a wire that the build names at two places, seed 529", "CB14:2>CB1:2", 120),
    ],
)
def test_the_way_through_the_names_of_a_point_is_the_shortest(
    name: str, wire: str, links: int
) -> None:
    found = [links_of(ways) for ways in _ways(_EXACT[name])[wire]]
    assert links in [len(way) for way in found if way is not None]


def test_a_wire_around_a_ring_keeps_the_shorter_way_whichever_line_is_drawn_first(
    tumbler,
) -> None:
    wire = next(w for w in tumbler.wires if w.start != w.end and not w.drawn)
    ends = (Port(wire.start, wire.point), Port(wire.end, wire.point))
    for order in ((0, 1), (1, 0)):
        pen = Pen()
        pen.put(0, 0, Cell("part", "", 0, 0, Port(None, None), ends[0]))
        pen.put(0, 4, Cell("part", "", 1, 0, ends[1], Port(None, None)))
        # The way along track 0 takes 4 links, and the way down to track 1 and back takes 6.
        for k in order:
            if k == 0:
                pen.along(0, 0, 4, wire.point)
            else:
                pen.across(1, 0, 1, wire.point)
                pen.along(1, 1, 3, wire.point)
                pen.across(3, 0, 1, wire.point)
        cells, runs = compose.stamp(tumbler, pen.finish(5).cells, lambda _: "", None)
        on, off = cells[0, 2].east, cells[1, 2].east
        assert runs[wire.id] == 4, order
        assert on is not None and wire.id in on.wires, order
        assert off is not None and wire.id not in off.wires, order


def test_two_lines_that_cross_are_a_crossing_and_never_a_join() -> None:
    _, found = _one("    with power(L1, L2, L3):\n        with wire(CB1): load(MTR1)\n")
    assert [cell for cell in found.cells.values() if cell.token == "crossing"]
    assert not [c for c in found.cells.values() if c.token == "wire" and len(c.sides) == 4]


def test_a_wire_cell_with_four_open_sides_is_reported() -> None:
    built, found = _one("    with power(L1, L2, L3):\n        with wire(CB1): load(MTR1)\n")
    at = next(at for at, cell in found.cells.items() if cell.token == "crossing")
    joined = {**found.cells, at: replace(found.cells[at], token="wire")}
    crossed = replace(found, cells=joined)
    assert "join" in {f.kind for f in check(crossed, built, ladders(built)[0])}


def test_a_name_of_three_points_is_one_glyph_across_its_rails() -> None:
    _, found = _one(
        "    with power(L1, L2, L3):\n        with wire(CB1) as T1: ...\n"
        "    with power(T1): load(MTR1)\n"
    )
    going = [g for g in found.glyphs if g.kind == "point" and g.text == "T1"]
    # The row ends at one glyph of three names, and the later block starts under one name.
    assert sorted((g.lines, g.across) for g in going) == [(3, False), (3, True)]


def test_the_arrow_of_a_row_of_one_line_with_no_body_stands_on_the_line() -> None:
    _, found = _one(
        "    with power(P, ret=N1):\n        with wire(LS1.no) as X1: ...\n"
        "    with power(X1, ret=N1): load(R1)\n"
    )
    (switch,) = [g for g in found.glyphs if g.text == "LS1"]
    (arrow,) = [g for g in found.glyphs if g.kind == "point" and not g.across]
    assert arrow.track == switch.track


def test_the_arrow_of_a_row_with_a_load_has_a_track_of_its_own() -> None:
    _, found = _one(
        "    with power(P, ret=N1):\n        with wire(LS1.no) as X1: load(R1)\n"
        "    with power(X1, ret=N1): load(R2)\n"
    )
    (load,) = [g for g in found.glyphs if g.text == "R1"]
    (arrow,) = [g for g in found.glyphs if g.kind == "point" and not g.across]
    assert arrow.track == load.track + 1


def test_the_names_of_a_row_of_three_lines_stand_on_tracks_of_their_own() -> None:
    _, found = _one(
        "    with power(L1, L2, L3):\n        with wire(CB1) as T1: ...\n"
        "    with power(T1): load(MTR1)\n"
    )
    (breaker,) = [g for g in found.glyphs if g.text == "CB1"]
    (going,) = [g for g in found.glyphs if g.kind == "point" and not g.across]
    assert going.lines == 3
    assert going.track == breaker.track + breaker.lines
    assert [found.tracks[going.track + i].kind for i in range(3)] == ["row", "line", "line"]


@pytest.mark.parametrize("name", sorted(shapes.UNDER_OTHER_ROWS))
def test_a_row_ends_at_its_name_when_a_line_inside_it_starts_at_the_name(name: str) -> None:
    built, found = _one(shapes.UNDER_OTHER_ROWS[name])
    assert check(found, built, ladders(built)[0]) == []
    ends = {g.text for g in found.glyphs if g.kind == "point" and g.column == found.end}
    named = {row.group(1) for row in re.finditer(r" as (\w+):", shapes.UNDER_OTHER_ROWS[name])}
    assert ends == named


@pytest.mark.parametrize("name", sorted(shapes.ON_THE_LINE))
def test_a_block_that_goes_on_from_the_line_of_its_row_prints_no_name(name: str) -> None:
    built, found = _one(shapes.ON_THE_LINE[name])
    assert [f for f in built.findings if f.level == "error"] == []
    assert [g.text for g in found.glyphs if g.kind == "point"] == []


@pytest.mark.parametrize("name", sorted(shapes.PAST_A_TERMINAL))
def test_a_block_whose_wire_starts_before_a_terminal_leaves_the_line_of_the_terminal(
    name: str,
) -> None:
    built, found = _one(shapes.PAST_A_TERMINAL[name])
    assert [f for f in built.findings if f.level == "error"] == []
    assert undrawn([found], built, ladders(built)[0]) == []


@pytest.mark.parametrize("name", sorted(shapes.LINE_STARTS))
def test_a_line_runs_from_where_its_wire_starts_and_prints_the_names_that_it_needs(
    name: str,
) -> None:
    rows, names = shapes.LINE_STARTS[name]
    built, found = _one(rows)
    (sheet,) = ladders(built)
    assert [f for f in built.findings if f.level == "error"] == []
    assert check(found, built, sheet) == []
    assert flaws(found, built, sheet) == []
    printed = [g.text for g in found.glyphs if g.kind in ("point", "rail") and g.text != "N1"]
    assert sorted(printed) == names


# Rows that use one `as` name. A name stands for the row that Python binds it to.
# Each lists the kind and the text of each name that the sheets print for such a row.
ONE_NAME: dict[str, tuple[str, list[list[tuple[str, str]]]]] = {
    # Both rows are on one point, because the header bypasses its own switch.
    "one in the other, on one point": (
        "    with power(P, ret=N1):\n"
        "        with wire(TB[3], TB[4]) as X:\n"
        "            with power(P):\n"
        "                with wire(Or(And(X, LS5.no), LS6.no, X)) as X:\n"
        "                    with wire(Or(X)): load(R6)\n",
        [[("point", "X")] * 4],
    ),
    # A composer that asks only for the names on the point draws this one right too.
    "one in the other, and each starts a line": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X:\n"
        "            with wire(LS2.no, Or(And(X, LS3.no), LS4.no)): load(R1)\n"
        "            with wire(TB[1]) as X:\n"
        "                with wire(LS5.no, Or(And(X, LS6.no), LS7.no)): load(R2)\n"
        "                load(R3)\n",
        [[("point", "X")] * 4],
    ),
    "one in the other, and a block from the outer row": (
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1) as (A, B, C):\n"
        "            outer = A, B, C\n"
        "            load(MTR1)\n"
        "            with wire(CB2) as (A, B, C):\n"
        "                load(MTR2)\n"
        "                with power(*outer): load(MTR3)\n",
        [[("point", text) for text in "AABBCC"]],
    ),
    "the rows of a loop, and a block from the last": (
        "    with power(P, ret=N1):\n"
        "        for switch, relay in ((LS1, R1), (LS2, R2), (LS3, R3)):\n"
        "            with wire(switch.no) as X: load(relay)\n"
        "        with power(X): load(R4)\n",
        [[("point", "X")] * 2],
    ),
    "two rows, and a block of another sheet from the second": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X: load(R1)\n"
        "        with wire(LS2.no) as X: load(R2)\n"
        'with Sheet("T"):\n'
        "    with power(X, ret=N1): load(R3)\n",
        [[("arrow", "X")], [("arrow", "X")]],
    ),
    "a row on each of two sheets, and blocks from the first": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1.no) as X: load(R1)\n"
        'with Sheet("T"):\n'
        "    first = X\n"
        "    with power(first, ret=N1):\n"
        "        load(R3)\n"
        "        with wire(LS2.no) as X:\n"
        "            load(R2)\n"
        "            with power(first): load(R4)\n",
        [[("arrow", "X")], [("arrow", "X")] * 2],
    ),
}


@pytest.mark.parametrize("name", sorted(ONE_NAME))
def test_a_name_that_several_rows_use_stands_for_one_row_at_a_time(name: str) -> None:
    rows, names = ONE_NAME[name]
    built = ferrule.build(shapes._record(shapes.drawing(rows)))
    assert {f.code for f in built.findings if f.level == "error"} <= {"bypassed"}
    assert problems(built) == []
    printed = [
        sorted((g.kind, g.text) for g in grid(built, sheet).glyphs if g.kind in ("point", "arrow"))
        for sheet in ladders(built)
    ]
    assert printed == names


# The inner blocks from TC.P pick terminals of a bank that nothing feeds, so the bars of the bank
# must go on from the line of the block outside.
BANK_IN_A_BANK = """\
with power(TC.P, ret=N1):
    with power(TB.P):
        with power(TC.P):
            with power(TC.P):
                with wire(Or(LS1.no, LS2.no, LS3.no, LS4.no)): load(R1)
        load(R2)
    with wire(LS5.no): load(R3)
"""


@pytest.mark.parametrize("fed", [False, True])
def test_a_block_from_a_bank_goes_on_from_the_line_of_the_bank_past_another_bank(
    fed: bool,
) -> None:
    built = ferrule.build(shapes._record(probes.bank_sheet(BANK_IN_A_BANK, fed)))
    assert problems(built) == []


def test_a_name_that_a_header_prints_on_the_line_of_its_row_stands_at_no_end() -> None:
    _, found = _one(
        "    with power(P, ret=N1):\n        with wire(LS1.no) as X:\n"
        "            load(R1)\n            with wire(Or(And(X, LS2.no), LS3.no)):\n"
        "                load(R2)\n                with power(X): load(R3)\n"
    )
    names = [g for g in found.glyphs if g.kind == "point"]
    # The header prints one, and the line of R3 starts at the other.
    assert len(names) == 2
    assert all(g.column < found.end for g in names)


def _one_text(
    steps: Callable[..., Iterator[tuple[object, object, tuple[str, object], str]]],
) -> Callable[..., Iterator[tuple[object, object, tuple[str, object], str]]]:
    """Return *steps*, the steps of a wire, without those from a name to a name of another text.

    The stamper takes such a step when nothing else joins the ends of a
    wire, because the names of one point stand for one place. A reader who
    follows a name looks for the same name.
    """

    def found(self, place, by):
        if place == ("across", "name"):
            yield from (step for step in steps(self, ("across", ""), by) if step[2][0] == "end")
            return
        for cost, run, to, how in steps(self, place, by):
            yield (
                cost,
                run,
                ("across", "name") if place[0] == "text" and to[0] == "across" else to,
                how,
            )

    return found


def _needless(built: BuiltProject, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Return each decision of the composer that prints a name of *built* in vain.

    There are two kinds: a line of a block starts afresh though a line
    outside the block is on its point, and a row ends at its name. It
    undoes one decision at a time and composes the sheet again. A decision
    is needless when the page then has fewer names and no flaw, a wire can
    still run from each name to the same name, and no name of a block
    stands alone. Two names that only work together, such as a block's name and the
    name at the end of its row, can both be needless without a report. A
    block from a bank is left out, because it never goes on from the line
    of another bank.
    """
    composer = compose._Composer
    real_on, lacking = composer._on, composer.lacking.fget
    assert lacking is not None
    asked: set[tuple[object, ...]] = set()
    undone: tuple[object, ...] | None = None

    def on(self, item, point, inherited, block, line):
        found, outside = real_on(self, item, point, inherited, block, line), inherited.get(point)
        if found is not None or outside is None or isinstance(item, BuiltBankRef):
            return found
        key = ("block", block.file, block.line, line)
        asked.add(key)
        return outside if key == undone else None

    def names(self) -> set[BuiltPointRef]:
        found = {("row", name) for name in lacking(self)}
        asked.update(found)
        return {name for kind, name in found if (kind, name) != undone}

    def named(found: Grid) -> int:
        return sum(glyph.kind in ("point", "rail") for glyph in found.glyphs)

    needless: list[str] = []
    with monkeypatch.context() as patched:
        patched.setattr(stamp._Ways, "_steps", _one_text(stamp._Ways._steps))
        patched.setattr(composer, "_on", on)
        patched.setattr(composer, "lacking", property(names))
        for sheet in ladders(built):
            asked.clear()
            undone = None
            usual = grid(built, sheet)
            for undone in sorted(asked, key=str):
                tried = grid(built, sheet)
                kind, name = undone[0], undone[1]
                alone = (
                    kind == "row"
                    and isinstance(name, BuiltPointRef)
                    and any(g.text == name.name for g in tried.glyphs)
                )
                if not alone and named(tried) < named(usual) and not flaws(tried, built, sheet):
                    needless.append(f"sheet {sheet.number}: {undone}")
    return needless


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_a_shape_prints_no_name_that_its_lines_can_do_without(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _needless(ferrule.build(shapes._record(SHAPES[name])), monkeypatch) == []


# The header names the point of its own source, and that point's wire starts at a terminal. A
# line from the terminal to the first branch of the `Or` would run through the switch.
THROUGH_A_PART = {
    "a switch": (
        "    with power(P, ret=N1):\n        with wire(TB[1]) as X1: load(R1)\n"
        "    with power(P, ret=N1):\n        with wire(LS2.no, Or(X1, X1)): load(R2)\n"
    ),
    # The wires of the motor start at the terminals. Straight lines would run through the second
    # branch of the `Or` between the two.
    "a branch of an or": (
        "    with power(L1, L2, L3):\n        with wire(CB1) as T1: ...\n"
        "    with power(T1):\n"
        "        with wire(TB[1, 2, 3]) as T2:\n"
        "            with wire(Or(T1, T1)):\n"
        "                with wire(CB2):\n"
        "                    with power(T2): load(MTR1)\n"
    ),
}


@pytest.mark.parametrize("name", sorted(THROUGH_A_PART))
def test_a_line_from_a_terminal_runs_through_no_part_of_the_row(name: str) -> None:
    built, found = _one(THROUGH_A_PART[name])
    assert check(found, built, ladders(built)[0]) == []


def test_a_row_ends_at_no_name_when_the_block_inside_it_goes_on_from_its_line() -> None:
    _, found = _one(
        "    with power(P, ret=N1):\n        with wire(LS1.no) as X1:\n"
        "            load(R1)\n            with power(X1): load(R2)\n"
    )
    assert [g.text for g in found.glyphs if g.kind == "point"] == []


def test_a_block_goes_on_from_a_line_that_joined_its_name_in_an_or() -> None:
    _, found = _one(
        "    with power(P, ret=N1):\n        with wire(LS1.no) as X1: load(R1)\n"
        "    with power(P, ret=N1):\n        with wire(Or(X1, LS2.no)):\n"
        "            load(R2)\n            with power(X1): load(R3)\n"
    )
    assert [g for g in found.glyphs if g.kind == "point" and g.across] == []


TWO_SHEETS = """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("A"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
{here}with Sheet("B"):
    with power(X1, ret=N1): load(R2)
"""


def test_a_name_is_an_arrow_only_where_the_line_goes_on_to_another_sheet(tmp_path: Path) -> None:
    built = build_text(tmp_path, TWO_SHEETS.format(here=""), "panel.py")[1]
    first, second = (grid(built, sheet) for sheet in ladders(built))
    assert [(g.kind, g.text) for g in first.glyphs if g.text == "X1"] == [("arrow", "X1")]
    assert [(g.kind, g.text) for g in second.glyphs if g.text == "X1"] == [("arrow", "X1")]
    tokens = {c.token for found in (first, second) for c in found.cells.values() if c.glyph}
    assert "arrow" in tokens
    assert problems(built) == []


def test_a_name_of_a_point_of_the_same_sheet_is_no_arrow() -> None:
    _, found = _one(
        "    with power(P, ret=N1):\n        with wire(LS1.no) as X1: load(R1)\n"
        "    with power(X1, ret=N1): load(R2)\n"
    )
    assert sorted(g.kind for g in found.glyphs if g.text == "X1") == ["point", "point"]
    assert "arrow" not in {cell.token for cell in found.cells.values()}


def test_a_page_without_the_arrow_to_another_sheet_is_reported(tmp_path: Path) -> None:
    built = build_text(tmp_path, TWO_SHEETS.format(here=""), "panel.py")[1]
    sheet = ladders(built)[0]
    found = grid(built, sheet)
    (index,) = [i for i, g in enumerate(found.glyphs) if g.kind == "arrow"]
    # The line from LS1:14 that went on to the arrow ends at nothing now, too, and the wire from
    # LS1:14, which the sheet draws as far as the arrow, is not drawn whole.
    assert [f.text for f in check(without(found, index), built, sheet)] == [
        "the arrow of LS1:14",
        "the line of LS1:14>R2:A1 at LS1:14",
        "LS1:14>R2:A1",
    ]


def test_each_symbol_of_a_glyph_is_in_the_symbol_set(tumbler, tmp_path: Path) -> None:
    builds = [tumbler, ferrule.build(ferrule.record(PUMP))]
    builds += [build_text(tmp_path, probes.SOURCES[name], "panel.py")[1] for name in PROBES]
    seen = set()
    for built in builds:
        for sheet in ladders(built):
            for glyph in grid(built, sheet).glyphs:
                if glyph.kind in NAME_KINDS:
                    assert glyph.symbol is None, glyph
                else:
                    assert glyph.symbol in symbols.SYMBOLS["ansi"], glyph
                    seen.add(glyph.symbol)
    assert len(seen) > 10


def test_a_line_from_a_bank_draws_its_terminal_once(tmp_path: Path) -> None:
    # Two lines of the block start at one terminal of the bank. The second line runs from the
    # cell that the first line drew. The feed lands on TB:1, and the block draws TB:1 too.
    built = build_text(tmp_path, probes.SOURCES[probes.EVERY_KIND], "panel.py")[1]
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    starts = [
        str(w.start) for w in built.wires if w.kind == "wire" and str(w.start).startswith("TB:")
    ]
    derived = sorted(g.text for g in found.glyphs if g.kind == "derived")
    assert derived == sorted(f"TB-{pin.partition(':')[2]}" for pin in set(starts))
    assert len(set(starts)) < len(starts)


def test_a_prox_has_a_stub_for_the_return_pin_that_no_part_holds() -> None:
    _, found = _one(
        "    with power(P, ret=N1):\n        with wire(PX1): load(R1)\n    PX1.pin(Return, N1)\n"
    )
    (stub,) = found.stubs
    assert (found.glyphs[stub.glyph].text, stub.name) == ("PX1", "return")
    assert [str(p.pin) for p in stub.pins] == ["PX1:BU"]


def test_a_grid_that_is_told_nothing_of_the_symbols_hangs_a_stub_under_any_part(tumbler) -> None:
    sheet = next(s for s in tumbler.sheets if s.number == 9)
    found = grid(tumbler, sheet)
    assert [(found.glyphs[s.glyph].text, s.name) for s in found.stubs] == [("MTR2", "earth")]
    assert check(found, tumbler, sheet) == []
    told = grid(tumbler, sheet, carries)
    assert told.stubs == ()
    assert check(told, tumbler, sheet) == []


# ── Composed drawings ─────────────────────────────────────────────────

# How many composed drawings the usual run composes. They are the same on every run.
BOUNDED = 150
# How many composed drawings `make test-hypothesis` composes, in SHARDS tests of
# MANY // SHARDS each, so that the workers can run them at the same time.
MANY = 3000
SHARDS = 6


def _clean(text: str, removals: bool = True, sample: int | None = None) -> None:
    assert problems(ferrule.build(shapes._record(text)), removals, sample) == []


# In each of these, branches of an `Or` end at TB[1] and at a name. The inner branches bring
# circuits together that may not meet, and the build leaves out the wires that join them.
OR_AT_TERMINAL = {
    "two names": """\
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R2)
    with power(P, ret=N1):
        with wire(LS2.no) as X2: load(R3)
    with power(P, ret=N1):
        load(R1)
    with power(P, ret=N1):
        with wire(Or(And(X1, Or(X2, LS3.no, And(LS4.no, LS5.no))), And(X1, TB[1]))) as Z1: ...
    with power(Z1, ret=N1): load(R4)
""",
    "an Or ahead": """\
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS4.no) as X2: load(R2)
    with power(P, ret=N1):
        with wire(Or(X1, X1), R1.contact):
            with wire(Or(Or(And(LS2.no, LS3.no), X2), And(X1, TB[1]))) as Z1: ...
    with power(P, ret=N1):
        load(R4)
    with power(Z1, ret=N1): load(R3)
""",
}


@pytest.mark.parametrize("name", OR_AT_TERMINAL)
def test_an_or_that_ends_at_a_terminal_and_a_name_composes_to_a_grid_that_checks_clean(
    name: str,
) -> None:
    rows = OR_AT_TERMINAL[name]
    relays = [
        f'    R{n} = ControlRelay("R{n}")'
        + ("" if f"R{n}.contact" in rows else '.spare("contact")')
        for n in range(1, 5)
    ]
    used = [n for n in range(1, 6) if f"LS{n}." in rows]
    _clean(
        "from ferrule import *\nfrom ferrule.hardware.generic import *\n\n"
        'P, N1 = Rail.supply("P", "N1")\nwith Location("Main"):\n'
        + "\n".join([*relays, *(f'    LS{n} = LimitSwitch("LS{n}")' for n in used)])
        + '\n    TB = Strip("TB", T=Terminals(1, wires=4))\nwith Sheet("S"):\n'
        + rows,
        sample=SAMPLE,
    )


def test_a_fixed_set_of_composed_drawings_composes_to_grids_that_check_clean() -> None:
    # Hypothesis's pytest plugin puts the `hypothesis` marker on every test that `given`
    # decorates, and the usual run leaves that marker out. So `given` decorates a function
    # inside this test, as in tests/test_shapes.py.
    @settings(
        max_examples=BOUNDED,
        derandomize=True,
        database=None,
        deadline=None,
        suppress_health_check=shapes.SLOW,
    )
    @given(drawings())
    def run(text: str) -> None:
        # The fixed set takes each glyph away on one drawing in 10, to keep the usual run short.
        seen.append(text)
        _clean(text, removals=len(seen) % 10 == 0)

    seen: list[str] = []

    run()


def test_a_fixed_set_of_blocks_from_a_bank_composes_to_grids_that_check_clean() -> None:
    @settings(
        max_examples=25,
        derandomize=True,
        database=None,
        deadline=None,
        suppress_health_check=shapes.SLOW,
    )
    @given(probes.bank_blocks())
    def run(text: str) -> None:
        _clean(text)

    run()


def test_a_fixed_set_of_nested_drawings_checks_clean_and_prints_no_name_in_vain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    @settings(
        max_examples=BOUNDED,
        derandomize=True,
        database=None,
        deadline=None,
        suppress_health_check=shapes.SLOW,
    )
    @given(nestings())
    def run(text: str) -> None:
        built = ferrule.build(shapes._record(text))
        if any(finding.level == "error" for finding in built.findings):
            return
        seen.append(text)
        assert problems(built, removals=False) == []
        assert _needless(built, monkeypatch) == []

    seen: list[str] = []
    run()
    assert len(seen) > BOUNDED // 2


@settings(max_examples=MANY // SHARDS, deadline=None, suppress_health_check=shapes.SLOW)
@given(text=nestings())
def test_every_nested_drawing_draws_each_wire_along_names_of_one_text(text: str) -> None:
    built = ferrule.build(shapes._record(text))
    if any(finding.level == "error" for finding in built.findings):
        return
    _clean(text, removals=False)
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(stamp._Ways, "_steps", _one_text(stamp._Ways._steps))
        for sheet in ladders(built):
            assert flaws(grid(built, sheet), built, sheet) == []


@pytest.mark.parametrize("shard", range(SHARDS))
@settings(max_examples=MANY // SHARDS, deadline=None, suppress_health_check=shapes.SLOW)
@given(text=drawings())
def test_every_composed_drawing_composes_to_a_grid_that_checks_clean(shard: int, text: str) -> None:
    _clean(text, sample=SAMPLE)


@settings(max_examples=300, deadline=None, suppress_health_check=shapes.SLOW)
@given(text=probes.bank_blocks())
def test_every_block_from_a_bank_composes_to_a_grid_that_checks_clean(text: str) -> None:
    built = ferrule.build(shapes._record(text))
    assert problems(built, sample=SAMPLE) == []
    # The pages of a cut sheet hold the stamps of the sheet too.
    pages = package(built).pages
    for sheet in ladders(built):
        whole = composed(built, sheet, STYLE)
        grids = [page.placed.grid for page in pages if page.number == sheet.number]
        for each in grids:
            assert leg_faults(each, built, whole) == [], each.label
        assert count_faults(grids, whole) == [], sheet.number


# ── Sheets from a bank that is full or fed by nothing ─────────────────


def _bank_checked(text: str, sample: int | None = None) -> tuple[BuiltProject, list[Hole]]:
    """Check each ladder sheet of *text* as `_bank_clean()` does, and return what `holes()` finds.

    Everything but the glyphs that the check misses must be clean.
    *sample* goes to `holes()`.
    """
    built = ferrule.build(shapes._record(text))
    errors = {f.code for f in built.findings if f.level == "error"}
    # The sheets mark every pin of the PLC as spare, its 0 V pin too (`reference-supply`).
    allowed = {"not-fed", "unconnected-pin", "spare-connected", "reference-supply"}
    assert errors <= allowed, errors
    assert problems(built, removals=False) == []
    whole = package(built)
    for sheet in ladders(built):
        grids = [page.placed.grid for page in whole.pages if page.number == sheet.number]
        assert check_pages(grids, built, sheet) == [], sheet.number
    assert page_checks.silent_faults(whole) == []
    return built, holes(built, sample)[0]


def _bank_clean(text: str, sample: int | None = None) -> BuiltProject:
    """Assert that each ladder sheet of *text* checks clean, uncut and on the pages of the package.

    The check reports each glyph taken away that it must (`problems`), and
    every text of a slot on the pages prints. The build reports no error
    but `not-fed` and the pins that the drawing leaves free.
    `test_cut` cuts the same sheets to small pages. *sample* goes to
    `holes()`.
    """
    built, found = _bank_checked(text, sample)
    assert [_hole_text(hole) for hole in found] == []
    return built


_TWO_BANKS = """\
from ferrule import *
from ferrule.hardware.generic import *
P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    TB = Strip("TB", P=Bank(8))
    TC = Strip("TC", P=Bank(8))
{relays}
with Sheet("S1"):
    with power(P): feed(TB.P)
    with power(P): feed(TC.P)
{blocks}"""


@pytest.mark.parametrize(
    "blocks",
    [
        # TC.P nests in TB.P, on the same point P. Its line runs from TC-1 by the bar, not from
        # TB-1's line.
        "    with power(TC.P, ret=N1):\n"
        "        load(R1)\n"
        "    with power(TB.P, ret=N1):\n"
        "        load(R2)\n"
        "        with power(TC.P):\n"
        "            load(R3)\n",
        # TB.P nests in TC.P, which nests in TB.P. The inner TB.P goes on from the outer one's
        # line, past the block from TC.P, so that the bars from TB-1 run in strip order.
        "    with power(TB.P, ret=N1):\n"
        "        load(R1)\n"
        "        with power(TC.P):\n"
        "            load(R2)\n"
        "            with power(TB.P):\n"
        "                load(R3)\n"
        "                load(R4)\n"
        "        load(R5)\n"
        "    with power(TC.P, ret=N1):\n"
        "        load(R6)\n",
    ],
)
def test_a_block_from_a_bank_takes_its_line_from_its_own_bank(tmp_path: Path, blocks: str) -> None:
    # A block from a bank never hangs on the line of another bank on its point.
    # So the line of each terminal, up to the names that it starts at, holds only screws and
    # names of its own bank.
    relays = max(int(n) for n in re.findall(r"\bR(\d+)\b", blocks))
    text = _TWO_BANKS.format(
        relays="\n".join(
            f'    R{n} = ControlRelay("R{n}").spare("contact")' for n in range(1, relays + 1)
        ),
        blocks=blocks,
    )
    built = build_text(tmp_path, text, "panel.py")[1]
    assert [f.code for f in built.findings if f.level == "error"] == []
    assert problems(built) == []
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    # Each name stands apart, so that a net is one line from the names that start it.
    apart = replace(
        found,
        cells={
            at: replace(cell, w=replace(cell.w, point=f"{at}"))
            if cell.token == "name" and cell.w is not None
            else cell
            for at, cell in found.cells.items()
        },
    )
    for net in nets(apart):
        if any(p.pin is None and printed(p.names) == ("P",) for p in net.ports):
            continue  # the block that feeds both banks from the rail P
        screws = {
            tag_of(p.pin) for p in net.ports if p.pin is not None and tag_of(p.pin) in ("TB", "TC")
        }
        screws |= {tag_of(n) for p in net.ports for n in p.names if tag_of(n) in ("TB", "TC")}
        assert len(screws) <= 1, sorted(str(p.pin or p.names) for p in net.ports)


def test_a_block_from_another_bank_on_a_later_sheet_draws_its_bars() -> None:
    # TC.P nests in TB.P on S2, after TC.P starts a block of its own. Each block of TC.P goes
    # on from TC's line, so the bar TC:3>TC:4 is drawn.
    text = (
        _TWO_BANKS.replace("P=Bank(8))\n    TC", "P=Bank(2), N=Bank(2))\n    TC")
        .replace('TC = Strip("TC", P=Bank(8))', 'TC = Strip("TC", P=Bank(8), N=Bank(8))')
        .format(
            relays="\n".join(
                f'    R{n} = ControlRelay("R{n}").spare("contact")' for n in range(1, 11)
            )
            + "\n"
            + "\n".join(f'    LS{n} = LimitSwitch("LS{n}")' for n in range(1, 7)),
            blocks="    with power(TC.P, ret=N1):\n"
            "        with power(TC.P):\n"
            "            with wire(LS1.no): load(R1)\n"
            "        with wire(Or(LS2.no, LS3.no)): load(R2)\n"
            "        load(R3)\n"
            'with Sheet("S2"):\n'
            "    with power(TC.P, ret=N1):\n"
            "        load(R4)\n"
            "    with power(TB.P, ret=N1):\n"
            "        load(R5)\n"
            "        load(R6)\n"
            "        with power(TC.P):\n"
            "            load(R7)\n"
            "            with wire(LS4.no): load(R8)\n"
            "            load(R9)\n"
            "        with wire(Or(LS5.no, LS6.no)): load(R10)\n",
        )
    )
    built = ferrule.build(shapes._record(text))
    assert [
        fault for sheet in ladders(built) for fault in check(grid(built, sheet), built, sheet)
    ] == []


@pytest.mark.parametrize(
    "rows",
    [
        # The second block is on a sheet of its own.
        (
            "    with power(TB.P, ret=N1):\n        load(R1)\n        load(R2)\n        load(R3)\n"
            'with Sheet("S2"):\n'
            "    with power(TB.P, ret=N1):\n        load(R4)\n"
        ),
        # Both blocks are on one sheet.
        (
            "    with power(TB.P, ret=N1):\n        load(R1)\n        load(R2)\n        load(R3)\n"
            "    with power(TB.P, ret=N1):\n        load(R4)\n        load(R5)\n"
        ),
    ],
)
def test_a_name_of_a_bank_that_lists_another_bank_is_found(tmp_path: Path, rows: str) -> None:
    # The name `TB / P` gives the jumper bar that the line comes from. A terminal of another bank
    # on the same rail is wrong. A terminal of that bar feeds the line, but the name of the bank is
    # then missing from the page, unless another block on the page starts at the bank too.
    count = max(int(n) for n in re.findall(r"\bR(\d+)\b", rows))
    relays = "\n".join(
        f'    R{n} = ControlRelay("R{n}").spare("contact")' for n in range(1, count + 1)
    )
    text = _TWO_BANKS.format(relays=relays, blocks=rows)
    built = build_text(tmp_path, text, "panel.py")[1]
    assert [f.code for f in built.findings if f.level == "error"] == []
    tried = 0
    for sheet in ladders(built):
        found = grid(built, sheet)
        assert check(found, built, sheet) == []
        for at, cell in found.cells.items():
            if cell.token != "name" or cell.w is None:
                continue
            listed = [name for name in cell.w.names if tag_of(name) == "TB"]
            only = [glyph.text for glyph in found.glyphs].count("TB / P") == 1
            for tag, n in itertools.product(("TB", "TC"), range(1, 6)):
                if not listed:
                    break
                other = TerminalId(tag, str(n))
                names = tuple(other if name in listed else name for name in cell.w.names)
                cells = {**found.cells, at: replace(cell, w=replace(cell.w, names=names))}
                faults = check(replace(found, cells=cells), built, sheet)
                kinds = {fault.kind for fault in faults}
                assert ("undrawn" in kinds) == only, (tag, n, faults)
                assert bool(kinds - {"undrawn"}) == (tag == "TC"), (tag, n, faults)
                assert other not in listed or not faults, (tag, n, faults)
                tried += 1
    assert tried


def test_a_block_from_a_full_bank_goes_on_from_the_line_of_the_block_outside_it() -> None:
    # The two blocks have one rail, `TB / P`. The check finds the name taken away.
    _bank_clean(
        probes.bank_sheet(
            "with power(TB.P, ret=N1):\n    with power(TB.P):\n        load(R1)\n    load(R2)\n",
            size=1,
        )
    )


def test_two_rows_past_another_bank_each_draw_the_one_terminal_of_their_bank() -> None:
    # The wires to R1 and R4 both leave TB-1, and each row passes the symbol of it.
    _bank_clean(
        probes.bank_sheet(
            "with power(TB.P, ret=N1):\n"
            "    with power(TC.P):\n"
            "        with power(TB.P):\n"
            "            load(R1)\n"
            "        load(R2)\n"
            "    with power(TC.P):\n"
            "        load(R3)\n"
            "        with power(TB.P):\n"
            "            load(R4)\n",
            fed=False,
            size=1,
        )
    )


def test_a_block_from_a_bank_goes_on_from_the_rail_of_the_bank_past_another_bank() -> None:
    # The innermost block from TC.P goes on from the rail of the outer one, past the block from
    # TB.P. Its row passes TC-2 on that rail.
    _bank_clean(
        probes.bank_sheet(
            "with power(TC.P, ret=TB.N):\n"
            "    load(R6)\n"
            "    load(R7)\n"
            "with power(TC.P, ret=TB.N):\n"
            "    with power(TB.P):\n"
            "        with power(TC.P, ret=N2):\n"
            "            with wire(Or(And(LS1.no, LS2.no), LS3.no, LS4.no)): load(R8)\n"
            "    with wire(Or(LS5.no, LS6.no, And(LS7.no, LS8.no))): load(R9)\n"
            "    load(R15)\n"
            "    load(R16)\n",
            fed=False,
            size=4,
        )
    )


def test_a_block_from_a_bank_that_nothing_feeds_has_one_rail_past_another_bank() -> None:
    # Nothing feeds TB.P, and the innermost block picks TB-1, past the block from TC.P. TB-1 and
    # the TB-2 of the outer block hang on one rail.
    _bank_clean(
        probes.bank_sheet(
            "with power(TB.P, ret=N1):\n"
            "    with power(TC.P):\n"
            "        with power(TB.P):\n"
            "            with power(TB.P):\n"
            "                load(R1)\n"
            "                load(R2)\n"
            "    load(R3)\n",
            fed=False,
            size=4,
        )
    )


def test_a_sheet_from_a_bank_checks_clean_when_an_or_shares_the_first_terminal() -> None:
    # The third block and the Or of the fourth one take TB-9, and each draws it on its own rail.
    # Nothing else feeds TB-9 there, so the check reports the name taken away.
    text = probes.bank_sheet(
        "with power(TB.P, ret=TB.N):\n"
        "    with power(TB.P):\n"
        "        with wire(LS13.no):\n"
        "            load(R1)\n"
        "            sense(PLC1.x[1])\n"
        "            with wire(LS1.no, LS2.no, LS3.no, LS4.no, LS5.no): load(R2)\n"
        "            with wire(Or(LS6.no, And(LS7.no, LS8.no), And(LS9.no, LS10.no), And(LS11.no, LS12.no))): load(R3)\n"
        "        with wire(LS14.no): load(R4)\n"
        "        sense(PLC1.x[2])\n"
        "        with wire(LS15.no):\n"
        "            load(R5)\n"
        "            load(R6)\n"
        "            load(R7)\n"
        "        with wire(PLC1.y[1]): load(R8)\n"
        "    with wire(PLC1.y[2]): load(R9)\n"
        "    with wire(Or(And(LS16.no, LS17.no), And(LS18.no, LS19.no), LS20.no)): load(R10)\n"
        "    load(R11)\n"
        "    with power(TB.P, ret=N2):\n"
        "        with wire(LS23.no):\n"
        "            load(R12)\n"
        "            with wire(Or(LS21.no, LS22.no)): load(R13)\n"
        "        with wire(LS24.no, LS25.no): load(R14)\n"
        "        with wire(LS26.no): sense(PLC1.x[3])\n"
        "        with wire(LS27.no): load(R15)\n"
        "        load(R16)\n"
        "with power(TB.P, ret=TB.N):\n"
        "    with wire(LS28.no, LS29.no): load(R17)\n"
        "with power(TB.P, ret=TB.N):\n"
        "    with wire(LS30.no, LS31.no, LS32.no, LS33.no): load(R18)\n"
        "    with wire(PLC1.y[3]): load(R19)\n"
        "with power(TB.P, ret=TB.N):\n"
        "    with wire(Or(And(LS34.no, LS35.no), And(LS36.no, LS37.no), And(LS38.no, LS39.no), And(LS40.no, LS41.no))): load(R20)\n"
        "    sense(PLC1.x[4])\n"
    )
    _bank_clean(text)


def test_a_sheet_from_a_bank_checks_clean_when_a_block_starts_at_a_terminal() -> None:
    # The first block starts at the terminal TB-5 that the build picks for it, and its nested
    # blocks hang on that line. The block starts at TB-5, so the sheet asks for its cell.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n"
        "    with power(TB.P):\n"
        "        with power(TB.P, ret=N2):\n"
        "            with wire(LS1.no, LS2.no, LS3.no, LS4.no, LS5.no): load(R1)\n"
        "        with wire(Or(And(LS6.no, LS7.no), And(LS8.no, LS9.no), And(LS10.no, LS11.no), And(LS12.no, LS13.no))): load(R2)\n"
        "        with wire(Or(LS14.no, And(LS15.no, LS16.no))): load(R3)\n"
        "        with wire(PLC1.y[1]): load(R4)\n"
        "    with wire(LS17.no, LS18.no, LS19.no): load(R5)\n"
        "    with power(TB.P):\n"
        "        with wire(LS20.no): load(R6)\n"
        "    with wire(LS21.no): sense(PLC1.x[1])\n"
        "with power(TB.P, ret=N1):\n"
        "    with wire(PLC1.y[4]): load(R23)\n"
    )
    _bank_clean(text)


def _bank_pins(found: Grid) -> list[tuple[NodeId, Glyph]]:
    """Return the pin of each cell of *found* that draws the bank TB.P itself, with its glyph."""
    return [
        (port.pin, found.glyphs[cell.glyph])
        for cell in found.cells.values()
        for port in (cell.w, cell.e)
        if port is not None
        and port.pin is not None
        and port.pin == BankId("TB", "P")
        and cell.glyph is not None
    ]


def test_a_nested_output_and_a_later_output_each_draw_their_wire_into_v1() -> None:
    # The build brings TB:3>PLC1:V1 into V1 for the nested block's output. The last block starts
    # from the bank and brings no wire of its own. The check asks the line into V1 for the far
    # end of the wire that its port brings in, TB:3, and not for the last block's bank.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n"
        "    with wire(LS1.no): load(R1)\n"
        "with power(TB.P, ret=N1):\n"
        "    with wire(LS2.no): load(R2)\n"
        "    with power(TB.P):\n"
        "        with wire(PLC1.y[1]): load(R4)\n"
        "    with wire(LS3.no): load(R3)\n"
        "with power(TB.P, ret=N1):\n"
        "    with wire(PLC1.y[2]): load(R5)\n"
    )
    built = _bank_clean(text)
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    into = [cell.w for cell in found.cells.values() if cell.w and cell.w.pin == PinId("PLC1", "V1")]
    assert printed([port.wire for port in into]) == ["TB:3>PLC1:V1"]


def test_a_full_bank_is_drawn_once_as_the_wire_list_names_it() -> None:
    # One terminal takes two wires, so the build lands two rows on the bank itself
    # (strip-too-small). The sheet draws TB:P once, and both lines from it run from that cell.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n"
        "    with wire(LS1.no): load(R1)\n"
        "    with wire(LS2.no): load(R2)\n"
        "    with wire(LS3.no): load(R3)\n",
        size=1,
    )
    built = _bank_clean(text)
    assert "strip-too-small" in {f.code for f in built.findings}
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    ((pin, glyph),) = _bank_pins(found)
    assert (glyph.kind, glyph.text, glyph.pins) == ("derived", "TB:P", (("P", None),))
    # It prints the bank where a terminal prints its strip, and no screw.
    index = found.glyphs.index(glyph)
    printed = [e.text for e in layers(found, built, STYLE) if getattr(e.at, "glyph", None) == index]
    assert printed == ["TB:P"]


def test_the_name_of_a_full_bank_that_a_block_starts_from_is_asked_for() -> None:
    # TB.P is full after the first block, so the second block lands on TB:P itself and starts at
    # the name `TB / P`. The bar from TB:4 into TB:P joins the bank's pin to its terminals, so
    # the check finds the name taken away (seed 3 of the bank tests).
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n"
        "    with wire(Or(And(LS1.no, LS2.no), And(LS3.no, LS4.no), And(LS5.no, LS6.no), And(LS7.no, LS8.no),"
        " And(LS9.no, LS10.no))): load(R1)\n"
        "    load(R2)\n"
        "with power(TB.P, ret=N1):\n"
        "    with power(TB.P):\n"
        "        load(R3)\n"
        "        load(R4)\n",
        size=4,
    )
    built = _bank_clean(text)
    assert "strip-too-small" in {f.code for f in built.findings}
    assert (TerminalId("TB", "4"), BankId("TB", "P")) in {
        (w.start, w.end) for w in built.wires if w.kind == "bar"
    }


def test_a_block_from_a_full_bank_that_picks_nothing_hangs_its_lines_on_the_bar() -> None:
    # Nothing feeds TB.P, and the second block fills it, so its last Or lands on TB:P itself. The
    # first block picks nothing of TB, as only a block from TC.P is in it. Without the bar from
    # TB:4 into TB:P, its line drew TB:P alone and the second block's lane ended in the air.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n"
        "    with power(TC.P):\n"
        "        load(R1)\n"
        "with power(TB.P, ret=N1):\n"
        "    with wire(Or(And(LS1.no, LS2.no), And(LS3.no, LS4.no), And(LS5.no, LS6.no), And(LS7.no, LS8.no),"
        " And(LS9.no, LS10.no))): load(R2)\n"
        "    load(R3)\n"
        "    load(R4)\n"
        "    with wire(Or(And(LS11.no, LS12.no), And(LS13.no, LS14.no))): load(R5)\n",
        fed=False,
        size=4,
    )
    built = _bank_clean(text)
    assert {"not-fed", "strip-too-small"} <= {f.code for f in built.findings}


def test_a_block_from_a_full_bank_on_a_later_sheet_draws_the_bank_on_its_rail() -> None:
    # S picks TB:1 and TB:2, so the block on S2 picks TB:3 and the bank's own pin. Both hang on
    # the rail `TB / P`.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n    load(R1)\n    load(R2)\n    load(R3)\n",
        size=3,
        later="with power(TB.P, ret=N1):\n"
        "    with power(TB.P):\n"
        "        load(R4)\n"
        "        load(R5)\n"
        "        load(R6)\n",
    )
    built = _bank_clean(text)
    assert "strip-too-small" in {f.code for f in built.findings}


def test_a_block_from_a_bank_does_not_go_on_from_the_rail_of_another_bank() -> None:
    # On S2 the block from TC.P picks nothing of TC, and no row leaves its rail. The block from
    # TB.P in it is on the same point, and it still has a rail of its own, `TB / P`.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n    load(R1)\n    load(R2)\n",
        size=8,
        later="with power(TC.P, ret=N1):\n"
        "    with power(TB.P):\n"
        "        load(R3)\n"
        "        load(R4)\n",
    )
    _bank_clean(text)


def test_the_check_asks_for_no_pin_of_the_bank_that_a_block_starts_at() -> None:
    # On S the outer block picks nothing, so the build gives its line the bank's own pin, TB:P.
    # Only S2's wires land on TB:P. The row on S passes TB:1, which the block inside picks.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n    with power(TB.P):\n        load(R1)\n",
        fed=False,
        size=1,
        later="with power(TB.P, ret=N1):\n    load(R2)\n    load(R3)\n",
    )
    built = _bank_clean(text)
    assert {"not-fed", "strip-too-small"} <= {f.code for f in built.findings}


def test_a_block_that_goes_on_from_its_bank_s_line_asks_for_no_cell_of_the_bank() -> None:
    # The middle block picks no terminal, and its line goes on from the outer block's. Only a
    # wire of S2 ends at TB:P, so S2's page draws it and S's does not.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n"
        "    with power(TB.P):\n"
        "        with power(TC.P):\n"
        "            load(R1)\n"
        "    load(R2)\n"
        "    load(R3)\n",
        fed=False,
        size=1,
        later="with power(TB.P, ret=N1):\n    load(R4)\n",
    )
    built = _bank_clean(text)
    first, second = ladders(built)
    assert _bank_pins(grid(built, first)) == []
    page = grid(built, second)
    (at,) = [
        at for at, cell in page.cells.items() if BankId("TB", "P") in {p.pin for p in cell.ports}
    ]
    bare = replace(page, cells={k: cell for k, cell in page.cells.items() if k != at})
    lost = {f"{f.kind} {f.text}" for f in check(bare, built, second)}
    assert "undrawn TB:P, the end of TB:P>R4:A1" in lost


def test_the_check_reports_a_bank_s_wire_that_a_block_in_a_block_leaves_out() -> None:
    # The wires of the block inside end at TB:P, because the bank is full. A page without the
    # cell of TB:P is wrong, though the block around it starts from the same bank.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n"
        "    load(R1)\n"
        "    load(R2)\n"
        "    with power(TB.P):\n"
        "        load(R3)\n",
        fed=False,
        size=1,
    )
    built = _bank_clean(text)
    (sheet,) = ladders(built)
    page = grid(built, sheet)
    (at,) = [
        at for at, cell in page.cells.items() if BankId("TB", "P") in {p.pin for p in cell.ports}
    ]
    bare = replace(page, cells={k: cell for k, cell in page.cells.items() if k != at})
    lost = {f"{f.kind} {f.text}" for f in check(bare, built, sheet)}
    assert "undrawn TB:P, the end of TB:P>R3:A1" in lost


def test_the_rail_of_a_bank_gives_no_terminal() -> None:
    # On S2 the output's row brings in TB-3, the far end of S's wire into V1, and the block picks
    # TB-4. Each row passes its own terminal, and the name of the rail gives neither.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n"
        "    load(R1)\n"
        "    load(R2)\n"
        "    with wire(PLC1.y[1]): load(R3)\n",
        size=4,
        later="with power(TB.P, ret=N1):\n"
        "    with wire(LS1.no, LS2.no): load(R4)\n"
        "    with wire(PLC1.y[2]): load(R5)\n",
    )
    built = _bank_clean(text)
    (sheet,) = [s for s in ladders(built) if s.title == "S2"]
    glyphs = grid(built, sheet).glyphs
    assert [g.text for g in glyphs if g.text.startswith("TB")] == ["TB / P", "TB-4", "TB-3"]


def test_a_block_from_a_full_bank_that_picks_nothing_draws_nothing_of_the_bank() -> None:
    # TC is full on S, so S's last wire lands on TC:P. On S2 the block from TC.P picks nothing,
    # and only a block from TB.P is in it. So the page of S2 shows nothing of TC.
    text = probes.bank_sheet(
        "with power(TC.P, ret=N1):\n    load(R1)\n    load(R2)\n    load(R3)\n",
        fed=False,
        size=1,
        later="with power(TB.P, ret=N1):\n"
        "    load(R4)\n"
        "    with power(TC.P):\n"
        "        with power(TB.P):\n"
        "            load(R5)\n",
    )
    _bank_clean(text)


@pytest.mark.parametrize("style", [*STYLES.values(), Style()], ids=[*STYLES, "default"])
def test_a_full_bank_prints_its_name_on_the_page(style: Style) -> None:
    # The bank's text stands in the slot of a strip. A preset that joins a strip's text into the
    # screw's prints it alone when the glyph has no screw text.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n"
        "    with wire(LS1.no): load(R1)\n"
        "    with wire(LS2.no): load(R2)\n"
        "    with wire(LS3.no): load(R3)\n",
        size=1,
    )
    built = _bank_clean(text)
    pages = package(built, style)
    printed = [
        line.text
        for page in pages.pages
        for put in page.placed.puts
        if isinstance(at := page.placed.entries[put.entry].at, AtSlot)
        and page.placed.grid.glyphs[at.glyph].text == "TB:P"
        for line in put.texts
    ]
    assert printed == ["TB:P"]
    assert page_checks.silent_faults(pages) == []


@pytest.mark.parametrize(
    "blocks",
    [
        "with power(TB.P, ret=N1):\n"
        "    with wire(LS1.no): load(R1)\n"
        "    with wire(Or(LS2.no, LS3.no)): load(R2)\n"
        "    with wire(Or(LS4.no, LS5.no)): load(R3)\n",
        "with power(TB.P, ret=N1):\n"
        "    with wire(LS1.no): load(R1)\n"
        "    with power(TB.P):\n"
        "        with wire(Or(LS2.no, LS3.no)): load(R2)\n"
        "        with wire(Or(LS4.no, LS5.no)): load(R3)\n",
    ],
    ids=["block", "nested block"],
)
def test_the_check_reports_a_picked_terminal_cut_off_from_its_block(blocks: str) -> None:
    # Each row takes a terminal of the bank, which hangs on the block's trunk. Cut off from the
    # trunk, a terminal still holds the wires that leave it, and the check says that nothing on
    # its line feeds it. A nested block's line goes on from its parent's, so its
    # terminals hang on the same trunk.
    built = _bank_clean(probes.bank_sheet(blocks))
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    screws = {
        at: str(cell.w.pin)
        for at, cell in found.cells.items()
        if cell.token == "screw"
        and cell.w is not None
        and cell.w.wire is None
        and cell.w.pin is not None
    }
    assert sorted(screws.values()) == ["TB:1", "TB:2", "TB:3", "TB:4", "TB:5"]
    for (track, column), pin in screws.items():
        cells = dict(found.cells)
        trunk, screw = cells[track, column - 1], cells[track, column]
        cells[track, column - 1] = replace(trunk, sides=trunk.sides.replace("E", ""))
        cells[track, column] = replace(screw, sides=screw.sides.replace("W", ""))
        faults = check(replace(found, cells=cells), built, sheet)
        assert f"what feeds {pin}" in [fault.text for fault in faults], faults


def test_two_blocks_from_a_bank_can_each_draw_the_terminal_that_they_share() -> None:
    # Unfed seed 189, reduced. The Or's first branch takes its wire from TB:1, the terminal of
    # the first block. Each block draws TB:1 on its own rail.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n"
        "    with wire(LS1.no, LS2.no): load(R1)\n"
        "with power(TB.P, ret=N1):\n"
        "    with power(TB.P):\n"
        "        with wire(Or(LS3.no, LS4.no, LS5.no)): load(R2)\n"
        "    with wire(LS6.no):\n"
        "        with wire(LS7.no, LS8.no): load(R3)\n",
        fed=False,
    )
    _bank_clean(text)


def test_the_terminals_of_a_block_from_a_full_bank_hang_on_the_bank() -> None:
    # Nothing feeds a bank of four terminals, and the second block fills it. The terminals of each
    # block hang on its rail, and so does the symbol of the full bank.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n"
        "    with power(TB.P):\n"
        "        with power(TB.P):\n"
        "            load(R1)\n"
        "            with wire(Or(And(LS1.no, LS2.no), LS3.no, And(LS4.no, LS5.no))): load(R2)\n"
        "            with wire(LS6.no): load(R3)\n"
        "            with wire(PLC1.y[1]): load(R4)\n"
        "            load(R5)\n"
        "with power(TB.P, ret=N1):\n"
        "    with power(TB.P):\n"
        "        with wire(Or(LS7.no, LS8.no)): load(R6)\n",
        fed=False,
        size=4,
    )
    built = _bank_clean(text)
    assert "strip-too-small" in {f.code for f in built.findings}


def test_the_first_terminal_of_a_block_hangs_on_its_start_when_the_first_row_takes_none() -> None:
    # The second block's first row brings its line through the PLC's common, which the first
    # block wires, so it takes no terminal and the block starts at a name of the bank's point.
    # The terminal that the build picks for its second row is the block's first one, and it
    # hangs on that name. Nothing else feeds the terminal there, so the check reports the name
    # taken away. The third block draws the same terminal on its own rail, and
    # that does not let it off.
    text = probes.bank_sheet(
        "with power(TB.P, ret=TB.N):\n"
        "    with wire(PLC1.y[1]): load(R1)\n"
        "with power(TB.P, ret=TB.N):\n"
        "    with wire(PLC1.y[2]): load(R2)\n"
        "    with wire(LS1.no): load(R3)\n"
        "with power(TB.P, ret=TB.N):\n"
        "    load(R4)\n"
        "    load(R5)\n"
    )
    _bank_clean(text)


def test_a_bank_that_nothing_feeds_starts_at_a_name_of_its_rail() -> None:
    # No wire ends at TB:P, so no cell draws it. The outer block's line comes from the bank
    # itself, so it starts at a name of the bank's rail, as from a fed bank, and the nested block
    # goes on from that line to the terminal that the build picked. The build
    # reports the bank as not-fed.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n"
        "    with power(TB.P):\n"
        "        with wire(Or(LS1.no, And(LS2.no, LS3.no))): load(R1)\n",
        fed=False,
    )
    built = _bank_clean(text)
    assert "not-fed" in {f.code for f in built.findings}
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    assert _bank_pins(found) == []
    point = next(p.id for p in built.points if BankId("TB", "P") in p.pins)
    rails = [g for g in found.glyphs if g.kind == "rail" and g.text.startswith("TB")]
    ports = [found.cells[g.track, g.column].w for g in rails]
    assert [port.point if port else None for port in ports] == [point]


def test_a_block_from_a_bank_that_nothing_feeds_asks_for_no_cell_of_the_bank() -> None:
    # The middle block starts from the bank itself, and its line goes on from the outer block's
    # terminal. The check asks for no cell and no name of TB:P.
    text = probes.bank_sheet(
        "with power(TB.P, ret=N1):\n"
        "    with power(TB.P):\n"
        "        with power(TB.P, ret=N2):\n"
        "            with wire(LS1.no): load(R1)\n"
        "    with wire(LS2.no): load(R2)\n",
        fed=False,
    )
    built = _bank_clean(text)
    (sheet,) = ladders(built)
    assert _bank_pins(grid(built, sheet)) == []


# Whether a block feeds the banks, their size, whether the blocks return to a bank, and whether
# a second strip's bank starts some blocks.
BANK_KNOBS = covering(
    list(
        itertools.product(
            (True, False), probes.BANK_SIZES, (False, True), (False, True), (False, True)
        )
    )
)


@pytest.mark.parametrize(("fed", "size", "back", "two", "later"), BANK_KNOBS)
def test_a_fixed_set_of_sheets_from_a_bank_draws_clean(
    fed: bool, size: int, back: bool, two: bool, later: bool
) -> None:
    @settings(
        max_examples=8,
        derandomize=True,
        database=None,
        deadline=None,
        suppress_health_check=shapes.SLOW,
    )
    @given(probes.bank_sheets(fed, size, back, two, later))
    def run(text: str) -> None:
        _bank_clean(text)

    run()


@settings(max_examples=300, deadline=None, suppress_health_check=shapes.SLOW)
@given(
    text=st.tuples(
        st.booleans(),
        st.sampled_from(probes.BANK_SIZES),
        st.booleans(),
        st.booleans(),
        st.booleans(),
    ).flatmap(lambda knobs: probes.bank_sheets(*knobs))
)
def test_every_sheet_from_a_bank_draws_clean(text: str) -> None:
    _bank_clean(text, SAMPLE)
