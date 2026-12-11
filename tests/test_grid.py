"""Check the grid of each ladder sheet (`ferrule.grid`) against the build.

`grid()` composes the grid of a sheet from the built project. `check()`
then reads the nets from the cells alone and compares them with the wires
of the build. The tests run both over Tumbler, the pump, the drawings of
`tests/test_shapes.py`, the probe drawings of `tests/test_drawn.py` and
drawings that Hypothesis composes. `flaws()` adds the rules that the
check does not read from the cells. `unreported()` takes each glyph away
and asks the check to report it.
`left_out()` lists each part and each screw that today's layout draws and
the grid does not. `tests/test_grid_return.py` holds the tests of the
return side of a load.

The usual run composes a fixed set of Hypothesis drawings. `make
test-hypothesis` composes many more, and other ones on each run.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import get_args

import oracle
import pytest
import test_drawn as drawn
import test_shapes as shapes
from crossed import HYPOTHESIS
from grid_shapes import FOUND, ORDERS, RINGS, SHORTS
from hypothesis import given, settings
from once import drawn_twice, shared_faults, span_faults, undrawn, unspanned
from random_shapes import drawings
from test_build import build_text

import ferrule
from ferrule import symbols
from ferrule.built import (
    BuiltBranches,
    BuiltEnd,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPower,
    BuiltProject,
    BuiltRow,
    BuiltSheet,
    OddReturn,
    odd_returns,
)
from ferrule.grid.cells import (
    BACK,
    CUT_KINDS,
    NAME_KINDS,
    SIDES,
    STEP,
    Cell,
    Glyph,
    GlyphKind,
    Grid,
    cells_of,
    parts_of,
)
from ferrule.grid.compose import grid
from ferrule.grid.nets import check, nets
from ferrule.layout import SheetPlan, layout
from ferrule.rungs import rungs
from ferrule.style import STYLE, Style

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
TUMBLER = EXAMPLES / "tumbler" / "tumbler.py"
PUMP = EXAMPLES / "pump" / "pump.py"


def ladders(built: BuiltProject) -> list[BuiltSheet]:
    return [sheet for sheet in built.sheets if sheet.blocks]


def _refs(item: BuiltItem) -> list[BuiltPartRef]:
    """Return each part reference in *item*, at any depth."""
    match item:
        case BuiltPartRef():
            return [item]
        case BuiltLines():
            return list(item.places)
        case BuiltBranches():
            return [ref for each in item.items for ref in _refs(each)]
        case _:
            return []


def _named(
    item: BuiltPower | BuiltRow | BuiltEnd, switched: dict[str, OddReturn]
) -> list[BuiltPartRef]:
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
                if pin in switched:
                    found = found + list(switched[pin].contacts)
        return found
    found = [ref for each in item.body for ref in _named(each, switched)]
    if isinstance(item, BuiltRow):
        found += [ref for each in item.items for ref in _refs(each)]
    return found


def _strips(built: BuiltProject) -> set[str]:
    return {s.tag for s in built.strips} | {c.tag for c in built.cables}


def _cells(ref: BuiltPartRef, strips: set[str]) -> tuple[tuple[str | None, str | None], ...]:
    """Return the pins that the cell of each line of *ref* draws, on its W side and its E side.

    A part draws the first and the last pin of a line. A bank lists each
    terminal that the build picked on it, and its cell draws the first.
    """
    strip = ref.device in strips or ref.part is None
    return tuple(
        (
            line[0].pin if line else None,
            line[-1].pin if len(line) > 1 and not strip else None,
        )
        for line in ref.pins or ((),)
    )


def flaws(found: Grid, built: BuiltProject, sheet: BuiltSheet) -> list[str]:
    """Return each rule of the grid that *found* breaks, as a sentence.

    - A glyph names the pin of each port of its cells, and no other pin.
    - No wire cell has four open sides.
    - A row or an end draws each part reference as one glyph: the same
      device, part, form and pins. So does each contact of the odd
      return of a load.
    - The page draws a pin once. A pin that the rows name several times
      is drawn that many times.
    - Several parts of a block device can take a line in at one pin.
      Each wire into such a pin is drawn by the topmost line that brings
      it in. Each lower line that brings in the same wire leaves the W
      side of its cell empty (decisions #175, #189, #190, `drawn_twice`,
      `shared_faults`).
    - The grid draws every wire of the sheet (`undrawn`).
    - The parts of a block device on rows that follow each other are one
      span, which draws each of them on a line of its own (decisions
      #190, `span_faults`, `unspanned`).
    """
    out: list[str] = []
    strips = _strips(built)
    for index, glyph in enumerate(found.glyphs):
        cells = [found.cells[at] for at in cells_of(glyph)]
        if any(cell.glyph != index or cell.line != i for i, cell in enumerate(cells)):
            out.append(f"the cells of glyph {index} ({glyph.text}) name another glyph or line")
        ports = [
            tuple(port.pin.partition(":")[2] if port and port.pin else None for port in (c.w, c.e))
            for c in cells
        ]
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
    blocks = {d.tag for d in built.devices if d.drawn_as == "block"}
    # Each W pin that several parts of a block device take a line in at.
    takers: dict[str, set[str | None]] = {}
    for ref in refs:
        if ref.device in blocks:
            for w, _ in _cells(ref, strips):
                if w is not None:
                    takers.setdefault(w, set()).add(ref.part)
    shared = {pin for pin, parts in takers.items() if len(parts) > 1}

    def bare(pins: tuple[tuple[str | None, str | None], ...]) -> tuple[object, ...]:
        return tuple((None if w in shared else w, e) for w, e in pins)

    named = sorted((ref.device, ref.part or "", ref.nc, bare(_cells(ref, strips))) for ref in refs)
    placed = sorted(
        (
            g.device or "",
            part or "",
            g.nc,
            bare(tuple((c.w.pin if c.w else None, c.e.pin if c.e else None) for c in cells)),
        )
        for g in found.glyphs
        if g.kind in ("part", "terminal", "core", "end")
        for part, cells in _drawn(found, g)
    )
    if placed != named:
        out.append(f"the rows name {named}, and the glyphs are {placed}")
    out += drawn_twice([found], built)
    out += shared_faults([found], built, sheet)
    out += undrawn([found], built, sheet)
    out += span_faults(found)
    out += unspanned(found, built, sheet, lambda _: True)
    drawn = [p.pin for cell in found.cells.values() for p in cell.ports if p.pin is not None]
    asked = [pin for ref in refs for line in _cells(ref, strips) for pin in line if pin]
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
    todo = []
    for at in cells_of(found.glyphs[index]):
        todo += [(at, side) for side in cells.pop(at).sides]
    while todo:
        (track, column), side = todo.pop()
        at = (track + STEP[side][0], column + STEP[side][1])
        back = BACK[side]
        cell = cells.get(at)
        if cell is None or back not in cell.sides:
            continue
        if cell.token == "hop":
            cells[at] = replace(cell, token="wire", sides="NS" if back in "EW" else "EW")
            todo.append((at, side))
            continue
        sides = cell.sides.replace(back, "")
        if cell.token == "wire" and len(sides) < 2:
            del cells[at]
            todo += [(at, each) for each in sides]
        else:
            cells[at] = replace(cell, sides=sides)
    return replace(found, cells=cells)


def joined(found: Grid) -> set[frozenset[str]]:
    """Return what *found* joins: each group of pins and rails that a reader can follow.

    A group holds the pins of one net, and the rail and the screws that
    its names give. `nets()` has the names of one point on one net. Two
    nets with the same pin or rail are one group, because a reader takes
    two drawings of one screw for one screw.
    """
    groups: list[set[str]] = [{p.pin} for c in found.cells.values() for p in c.ports if p.pin]
    for net in nets(found):
        groups.append({name for p in net.ports for name in (p.pin, *p.names) if name})
    merged: list[set[str]] = []
    for ends in groups:
        for other in [each for each in merged if each & ends]:
            merged.remove(other)
            ends = ends | other
        if ends:
            merged.append(ends)
    return {frozenset(ends) for ends in merged}


def _drawn(found: Grid, glyph: Glyph) -> list[tuple[str | None, list[Cell]]]:
    """Return each part that *glyph* draws, with its cells: one line of a span, or every line."""
    cells = [found.cells[at] for at in cells_of(glyph)]
    if glyph.parts:
        return [(part, [cells[line]]) for line, part in enumerate(glyph.parts)]
    return [(glyph.part, cells)]


def silent(built: BuiltProject) -> tuple[list[str], list[str]]:
    """Take each glyph of each ladder sheet of *built* away, and return what the check does not report.

    The first list holds each glyph that the check must miss and does
    not. The second holds each name that the check does not miss, where
    the page joins the same pins and rails without it. Such a name has
    no line, or it stands beside another name that says the same.
    """
    holes: list[str] = []
    spare: list[str] = []
    for sheet in ladders(built):
        found = grid(built, sheet)
        for index, glyph in enumerate(found.glyphs):
            fewer = without(found, index)
            if check(fewer, built, sheet):
                continue
            text = f"sheet {sheet.number}: {glyph.kind} {glyph.text} at track {glyph.track}"
            if glyph.kind in NAME_KINDS and joined(fewer) == joined(found):
                spare.append(text)
            else:
                holes.append(text)
    return holes, spare


def left_out(found: Grid, built: BuiltProject, sheet: BuiltSheet) -> list[str]:
    """Return each part and each screw that today's layout draws on *sheet* and *found* does not.

    `ferrule.rungs.rungs` lists the glyphs of today's layout. A cell of
    the grid must hold a glyph of the same device, part and form for
    each part among them. It must print each screw among them, at a
    cell or in a name. The count and the place are not compared, because
    today's layout draws some screws once for each line and the grid
    draws each once. `check()` says whether each glyph stands on the
    right line.

    This rule goes when `ferrule.rungs` goes. The guarantee then rests on
    two rules that read the build alone. `flaws()` asks for one glyph for
    each part reference of a row, an end and an odd return
    (`ferrule.built.odd_returns`). `check()` asks for a cell at each
    screw that a wire of the sheet ends on.
    """
    strips = _strips(built)
    held = {cell.glyph for cell in found.cells.values() if cell.glyph is not None}
    parts = {
        (g.device, part, g.nc)
        for g in map(found.glyphs.__getitem__, held)
        for _, part in parts_of(g)
    }
    printed = _printed(found, strips)
    out: list[str] = []
    for glyph in rungs(built, sheet).glyphs:
        ref = glyph.ref
        if ref is None:
            continue
        if glyph.kind == "part" and ref.device not in strips and ref.part is not None:
            if (ref.device, ref.part, ref.nc) not in parts:
                out.append(f"sheet {sheet.number}: today's layout draws {ref.text}")
            continue
        for line in filter(None, ref.pins):
            tag, _, pin = line[0].pin.partition(":")
            text = f"{tag}-{pin}" if tag in strips else f"{tag} {pin}"
            if text not in printed:
                out.append(f"sheet {sheet.number}: today's layout draws {text}")
    # Today's layout can draw one screw at two places.
    return list(dict.fromkeys(out))


def problems(built: BuiltProject, removals: bool = True) -> list[object]:
    """Return what the check and the rules find on every ladder sheet of *built*.

    The list holds each part and each screw of today's layout that the
    grid leaves out. With *removals*, it holds each glyph that the check
    must miss and does not, too. That part takes most of the time.
    """
    out: list[object] = []
    for sheet in ladders(built):
        found = grid(built, sheet)
        out += check(found, built, sheet)
        out += flaws(found, built, sheet)
        out += left_out(found, built, sheet)
    return out + silent(built)[0] if removals else out


@pytest.fixture(scope="module")
def tumbler() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER))


# The shapes that today's layout cannot draw (`CANNOT` of tests/test_shapes.py) are among
# these, and so are the drawings where it sets a block aside.
SHAPES = {
    **shapes.generated(),
    **{name: shapes.drawing(rows) for name, rows in shapes.SHAPES.items()},
    **shapes.PINNED,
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
    assert len(ladders(tumbler)) == 6
    assert problems(tumbler) == []


def test_each_sheet_of_the_pump_draws_the_wires_of_the_build_and_no_other_line():
    built = ferrule.build(ferrule.record(PUMP))
    assert ladders(built)
    assert problems(built) == []


def test_no_net_of_a_sheet_holds_two_points(tumbler):
    for sheet in ladders(tumbler):
        assert all(len(net.points) <= 1 for net in nets(grid(tumbler, sheet)))


def test_each_motor_of_tumbler_has_a_stub_for_its_earth_pin(tumbler):
    found = grid(tumbler, next(s for s in tumbler.sheets if s.number == 2))
    stubs = {
        (found.glyphs[s.glyph].text, s.name, tuple(p.pin for p in s.pins)) for s in found.stubs
    }
    assert stubs == {("MTR1", "earth", ("MTR1:E",)), ("MTR2", "earth", ("MTR2:E",))}


# ── The check is sound ────────────────────────────────────────────────


def _mutations_are_reported(built: BuiltProject) -> None:
    for sheet in ladders(built):
        found = grid(built, sheet)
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
                changed += [replace(cell, w=replace(cell.w, wire=w)) for w in (None, "X:1>Y:1")]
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
        for i in range(len(found.stubs)):
            fewer_stubs = found.stubs[:i] + found.stubs[i + 1 :]
            assert check(replace(found, stubs=fewer_stubs), built, sheet), found.stubs[i]


def test_the_check_reports_every_wire_cell_taken_away_and_every_side_opened(tumbler):
    _mutations_are_reported(tumbler)


# Probe drawings whose grids have a lane beside a cell, a derived screw or a name at a return.
MUTATED = (
    drawn.EVERY_KIND,
    "screws, a return to another load under a bank",
    "return on a terminal",
)


@pytest.mark.parametrize("name", MUTATED)
def test_the_check_reports_every_mutation_of_a_probe(tmp_path: Path, name: str) -> None:
    _mutations_are_reported(build_text(tmp_path, drawn.SOURCES[name], "panel.py")[1])


def test_the_check_reports_a_load_that_the_page_leaves_out() -> None:
    built, found = _one(
        "    with power(P, ret=N1):\n        with wire(LS4):\n            load(R5)\n"
        "            load(R6)\n"
    )
    (sheet,) = ladders(built)
    (index,) = [i for i, g in enumerate(found.glyphs) if g.text == "R6"]
    kinds = {(f.kind, f.text) for f in check(without(found, index), built, sheet)}
    assert {("undrawn", "R6:A1"), ("undrawn", "R6:A2"), ("undrawn", "R6.coil")} <= kinds


def test_a_name_beside_a_name_that_says_the_same_is_spare() -> None:
    # `Or(X2, X3)` puts both names on one point. The page joins the same pins with one of them.
    built, _ = _one(
        "    with power(P, ret=N1):\n        with wire(LS1) as X2: load(R1)\n"
        "    with power(P, ret=N1):\n        with wire(LS2) as X3: load(R2)\n"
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


def shown(found: Grid) -> tuple[Counter[object], set[frozenset[str]]]:
    """Return what *found* draws and joins, with no track, no column and no wire number.

    A glyph of a pin counts by its symbol, its text and its pins. A
    block's own drawing of a screw and a line's drawing of it count the
    same. A name counts by its kind and its lines, because the number
    in its text follows the order of the rows.
    """
    glyphs: Counter[object] = Counter()
    for glyph in found.glyphs:
        if glyph.kind in NAME_KINDS:
            glyphs[glyph.kind, glyph.lines] += 1
        else:
            glyphs[glyph.symbol, glyph.text, glyph.pins, glyph.nc] += 1
    return glyphs, joined(found)


def _wires(built: BuiltProject) -> list[tuple[tuple[str, str], int | None]]:
    return sorted((wire.drawn or (wire.start, wire.end), wire.sheet) for wire in built.wires)


def _same_in_both_orders(first: BuiltProject, second: BuiltProject) -> None:
    # The build does not depend on the order of the blocks here, so the grid must not either.
    assert _wires(first) == _wires(second)
    assert sorted(f.code for f in first.findings) == sorted(f.code for f in second.findings)
    assert problems(second, removals=False) == []
    (one,), (other,) = ladders(first), ladders(second)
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


def test_a_block_above_the_row_that_draws_its_pin_runs_from_the_cell_of_that_pin(
    tmp_path: Path,
) -> None:
    built = build_text(tmp_path, ORDERS["a block from a pin of a relay module"][0], "panel.py")[1]
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    (at,) = [at for at, c in found.cells.items() if any(p.pin == "R5:14" for p in c.ports)]
    (coil,) = [at for at, c in found.cells.items() if any(p.pin == "R1:A1" for p in c.ports)]
    # The block stands above the row, so its line runs up from the cell and then right.
    assert coil[0] < at[0]
    assert any({"R5:14", "R1:A1"} <= {p.pin for p in net.ports} for net in nets(found))


# The shapes with two blocks or more and no `as` name. A block that starts from a name must
# stand after the row that names it, so those shapes have one order only.
TURNED = {
    name: other
    for name, text in SHAPES.items()
    if " as " not in text and (other := turned(text)) is not None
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
# Hypothesis found, and one shape in 12. Tumbler, the pump and the probes have each kind of
# glyph, and their tests take each glyph away too. `make test-hypothesis` does it on every
# shape.
REMOVALS = {*SHORTS, *FOUND, *sorted(set(SHAPES) - {*SHORTS, *FOUND})[::12]}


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


@pytest.mark.hypothesis
@pytest.mark.parametrize("name", sorted(set(SHAPES) - REMOVALS))
def test_the_check_misses_each_glyph_of_the_shape(name: str) -> None:
    assert silent(ferrule.build(shapes._record(SHAPES[name])))[0] == []


def test_the_usual_run_takes_a_glyph_of_each_kind_away(tumbler, tmp_path: Path) -> None:
    builds = [tumbler, ferrule.build(ferrule.record(PUMP))]
    builds += [build_text(tmp_path, drawn.SOURCES[name], "panel.py")[1] for name in PROBES]
    kinds = {g.kind for b in builds for sheet in ladders(b) for g in grid(b, sheet).glyphs}
    # A cut adds the other two kinds, and `tests/test_cut.py` takes those away.
    assert kinds == set(get_args(GlyphKind)) - CUT_KINDS


def test_the_shapes_that_the_layout_cannot_draw_are_among_the_shapes() -> None:
    assert len(shapes.CANNOT) == 3
    assert set(shapes.CANNOT) <= set(SHAPES)


# The probe "ODD" writes a symbol that no set lists, and its file has no sheet.
PROBES = sorted(set(drawn.TEXTS) - {"ODD"})


@pytest.mark.parametrize("name", PROBES)
def test_the_probe_composes_to_a_grid_that_checks_clean(tmp_path: Path, name: str) -> None:
    built = build_text(tmp_path, drawn.SOURCES[name], "panel.py")[1]
    assert ladders(built)
    assert problems(built) == []


def test_the_probe_that_is_left_out_has_no_ladder_sheet(tmp_path: Path) -> None:
    assert not ladders(build_text(tmp_path, drawn.SOURCES["ODD"], "panel.py")[1])


def _printed(found: Grid, strips: set[str]) -> set[str]:
    """Return each text that a sheet prints for a screw or a name of *found*.

    A name prints its text, and the parts of the text between " / " and
    ", " are texts too. A cell prints its pin as `TB-4` on a strip and as
    `R1 A2` on a device.
    """
    out: set[str] = set()
    for glyph in found.glyphs:
        if glyph.kind in NAME_KINDS:
            out.add(glyph.text)
            out.update(part for each in glyph.text.split(" / ") for part in each.split(", "))
    for cell in found.cells.values():
        for port in cell.ports:
            if port.pin is not None:
                tag, _, pin = port.pin.partition(":")
                out.add(f"{tag}-{pin}" if tag in strips else f"{tag} {pin}")
    return out


@pytest.mark.parametrize("name", sorted(drawn.SHOWN))
def test_the_grid_has_each_text_that_the_layout_of_today_shows_for_a_screw(
    tmp_path: Path, name: str
) -> None:
    # `ferrule.grid.screws` and `ferrule.rungs` both work out where a line starts and lands.
    # The texts that tests/test_drawn.py expects of the layout hold for the grid too.
    built = build_text(tmp_path, drawn.SOURCES[name], "panel.py")[1]
    printed = set().union(
        *(_printed(grid(built, sheet), _strips(built)) for sheet in ladders(built))
    )
    assert set(drawn.SHOWN[name][1]) <= printed


# ── The rules of a grid ───────────────────────────────────────────────


def test_a_contact_named_twice_draws_twice() -> None:
    built, found = _one("    with power(P, ret=N1):\n        with wire(Or(LS1, LS1)): load(R1)\n")
    assert [g.text for g in found.glyphs].count("LS1") == 2
    (sheet,) = ladders(built)
    assert check(found, built, sheet) == []
    assert flaws(found, built, sheet) == []


def test_two_lines_that_cross_are_a_hop_and_never_a_join() -> None:
    _, found = _one("    with power(L1, L2, L3):\n        with wire(CB1): load(MTR1)\n")
    assert [cell for cell in found.cells.values() if cell.token == "hop"]
    assert not [c for c in found.cells.values() if c.token == "wire" and len(c.sides) == 4]


def test_a_wire_cell_with_four_open_sides_is_reported() -> None:
    built, found = _one("    with power(L1, L2, L3):\n        with wire(CB1): load(MTR1)\n")
    at = next(at for at, cell in found.cells.items() if cell.token == "hop")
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
        "    with power(P, ret=N1):\n        with wire(LS1) as X1: ...\n"
        "    with power(X1, ret=N1): load(R1)\n"
    )
    (switch,) = [g for g in found.glyphs if g.text == "LS1"]
    (arrow,) = [g for g in found.glyphs if g.kind == "point" and not g.across]
    assert arrow.track == switch.track


def test_the_arrow_of_a_row_with_a_load_has_a_track_of_its_own() -> None:
    _, found = _one(
        "    with power(P, ret=N1):\n        with wire(LS1) as X1: load(R1)\n"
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


TWO_SHEETS = """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail("P"), Rail("N1")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").unused("contact")
    R2 = ControlRelay("R2").unused("contact")
with Sheet("A"):
    with power(P, ret=N1):
        with wire(LS1) as X1: load(R1)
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
        "    with power(P, ret=N1):\n        with wire(LS1) as X1: load(R1)\n"
        "    with power(X1, ret=N1): load(R2)\n"
    )
    assert sorted(g.kind for g in found.glyphs if g.text == "X1") == ["point", "point"]
    assert "arrow" not in {cell.token for cell in found.cells.values()}


def test_a_page_without_the_arrow_to_another_sheet_is_reported(tmp_path: Path) -> None:
    built = build_text(tmp_path, TWO_SHEETS.format(here=""), "panel.py")[1]
    sheet = ladders(built)[0]
    found = grid(built, sheet)
    (index,) = [i for i, g in enumerate(found.glyphs) if g.kind == "arrow"]
    assert [f.text for f in check(without(found, index), built, sheet)] == ["the arrow of LS1:2"]


def test_each_symbol_of_a_glyph_is_in_the_symbol_set(tumbler, tmp_path: Path) -> None:
    builds = [tumbler, ferrule.build(ferrule.record(PUMP))]
    builds += [build_text(tmp_path, drawn.SOURCES[name], "panel.py")[1] for name in PROBES]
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
    # cell that the first line drew.
    built = build_text(tmp_path, drawn.SOURCES[drawn.EVERY_KIND], "panel.py")[1]
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    starts = [w.start for w in built.wires if w.start.startswith("TB:") and w.start != "TB:1"]
    derived = sorted(g.text for g in found.glyphs if g.kind == "derived")
    assert derived == sorted(f"TB-{pin.partition(':')[2]}" for pin in set(starts))
    assert len(set(starts)) < len(starts)


def test_a_prox_has_a_stub_for_the_return_pin_that_no_part_holds() -> None:
    _, found = _one(
        "    with power(P, ret=N1):\n        with wire(PX1): load(R1)\n    PX1.pin(Return, N1)\n"
    )
    (stub,) = found.stubs
    assert (found.glyphs[stub.glyph].text, stub.name) == ("PX1", "return")
    assert [p.pin for p in stub.pins] == ["PX1:BU"]


# ── Tumbler against the lines that today's layout draws ───────────────


def _drawn_sets(built: BuiltProject, plan: SheetPlan, style: Style) -> set[frozenset[str]]:
    """Return the pins that the lines of *plan* join, as one set for each group of lines.

    The lines that touch are one group. A pin is in the group of each line
    that passes over a place where a symbol of the page has it. Every
    drawing of one screw is one screw. The groups under the names and the
    marks of one point are one group.
    """
    lines = [wire.points for wire in plan.wires]
    parent = list(range(len(lines)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def over(place: tuple[float, float]) -> list[int]:
        return [
            i
            for i, line in enumerate(lines)
            if any(oracle.on_straight(place, a, b) for a, b in pairwise(line))
        ]

    for i in range(len(lines)):
        for j in range(i + 1, len(lines)):
            if oracle._touches(lines[i], lines[j]):
                parent[find(i)] = find(j)
    places = dict(oracle._pin_places(built, plan))
    for pin, at in oracle._return_places(built, plan).items():
        places.setdefault(pin, []).extend(at)
    earth = {rail.name for rail in built.rails if rail.earth}
    for part in plan.parts:
        if not part.earth:
            continue
        sym = symbols.symbol(part.symbol, len(part.ys), part.ref.nc, style)
        at = symbols.place(sym, part.x, part.ys[0], style).pin("earth", 0)
        assert at is not None
        device = next(d for d in built.devices if d.tag == part.ref.device)
        for entry in device.pinned:
            if getattr(entry.target, "name", None) in earth:
                for pin in entry.pins:
                    places.setdefault(f"{device.tag}:{pin}", []).append((at.x, at.y))
    for ats in places.values():
        touched = [i for at in ats for i in over(at)]
        for i in touched[1:]:
            parent[find(i)] = find(touched[0])
    names: dict[str, list[int]] = {}
    for mark in plan.marks:
        if mark.kind != "dot" and mark.point is not None:
            names.setdefault(mark.point, []).extend(over((mark.x, mark.y)))
    for label in plan.labels:
        if label.role != "rail" or label.point is None:
            continue
        for i, line in enumerate(lines):
            top = min((line[0], line[-1]), key=lambda q: q[1])
            upright = abs(line[0][0] - line[-1][0]) < oracle.EPS
            if upright and abs(top[0] - label.x) < oracle.EPS and 0 <= top[1] - label.y <= 20:
                names.setdefault(label.point, []).append(i)
    for under in names.values():
        for i in under[1:]:
            parent[find(i)] = find(under[0])
    held: dict[int, set[str]] = {}
    for pin, ats in places.items():
        for at in ats:
            for i in over(at):
                held.setdefault(find(i), set()).add(pin)
    return {frozenset(pins) for pins in held.values()}


def test_each_sheet_of_tumbler_joins_the_pins_that_the_layout_of_today_joins(tumbler) -> None:
    # The layout draws in the style with no look, whose sizes it was made for.
    plain = Style()
    placements = layout(tumbler, plain)
    for sheet in ladders(tumbler):
        plans = [p for p in placements.sheets if p.label.split(".")[0] == str(sheet.number)]
        assert plans
        today = {pins for plan in plans for pins in _drawn_sets(tumbler, plan, plain)}
        found = {
            frozenset(port.pin for port in net.ports if port.pin)
            for net in nets(grid(tumbler, sheet, carries))
        } - {frozenset()}
        assert found == today, sheet.number


def test_a_grid_that_is_told_nothing_of_the_symbols_hangs_a_stub_under_any_part(tumbler) -> None:
    sheet = next(s for s in tumbler.sheets if s.number == 8)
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


def _clean(text: str, removals: bool = True) -> None:
    assert problems(ferrule.build(shapes._record(text)), removals) == []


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
    @given(drawn.bank_blocks())
    def run(text: str) -> None:
        _clean(text)

    run()


@pytest.mark.parametrize("shard", range(SHARDS))
@settings(max_examples=MANY // SHARDS, deadline=None, suppress_health_check=shapes.SLOW)
@given(text=drawings())
def test_every_composed_drawing_composes_to_a_grid_that_checks_clean(shard: int, text: str) -> None:
    _clean(text)


@settings(max_examples=300, deadline=None, suppress_health_check=shapes.SLOW)
@given(text=drawn.bank_blocks())
def test_every_block_from_a_bank_composes_to_a_grid_that_checks_clean(text: str) -> None:
    _clean(text)
