"""How a page draws a cable and a molded plug.

The cores of a cable on rows that follow each other stand in one capsule,
in one lane, with the marking of each core inside it. The capsule prints
the cable's tag over it, with the description under the tag. A cable split
over rows that do not follow each other has a capsule for each run. A
cable that a sheet draws once, with no spare, is a lone core. A shielded
cable's capsule is dashed, and the page draws no drain that no row states.
A spare core is a stub that ends "spare". A pin that a molded plug meets has
a chevron for each plug. A cordset, an extension and a receptacle draw no
core: their molded plugs draw chevrons at the device's pin. A ZIPLink
cable draws as a field cable does, between a pin and the module terminal
where its wire lands, and each of its pins that no row draws stands
joined to its terminal and to the card's pin. The rules
that hold on every composed drawing, that each run is one capsule, that
the cut splits a capsule only where a page ends, that the cores of a
pin's pre-made cables stand next to it, and Sam's ruling on pre-made
cables, are in `tests/once.py` (`uncabled`, `span_faults`, `pieces`,
`premade_faults`, `premade_rules`).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import page_checks
import page_drawings as pages
import pytest
from once import premade_faults, premade_rules, spares_once
from test_build import build_text
from test_cables import GOOD
from test_cut import check_pages
from test_grid import ladders, problems
from test_shapes import SHAPES, SHEETS, _record, check_grid, drawing
from ways import STYLES, WAYS, reading

import ferrule
from ferrule import symbols
from ferrule.built import BuiltPointRef, BuiltProject, BuiltRow
from ferrule.fonts import text_box
from ferrule.grid import layers
from ferrule.grid import page as page_steps
from ferrule.grid.cells import Cell, Glyph, Grid, Link, Port, cells_of
from ferrule.grid.compose import _Composer, grid
from ferrule.grid.cut import split
from ferrule.grid.nets import check
from ferrule.grid.overlaps import overlaps
from ferrule.grid.page import Package, Page, draw, package
from ferrule.grid.place import _Laid, _Placer
from ferrule.grid.placed import wires
from ferrule.grid.sheet import composed
from ferrule.grid.symbol import symbol
from ferrule.ids import PinId, TerminalId
from ferrule.scene import Arc, Box, Group, Line, Polyline, Scene, Text
from ferrule.style import Style

W1 = 'W1 = Cable("W1", "4C 16 AWG", cores=["BK", "WH", "RD", "GN"], ends=(PANEL, FIELD))\n'
W2 = 'W2 = Cable("W2", "2C SHLD 18 AWG", cores=["WH", "BK"], ends=(PANEL, FIELD), shield=PANEL)\n'
W3 = 'W3 = Cable("W3", cores=["BK", "WH", "RD"], ends=(PANEL, FIELD))\n'
W5 = 'W5 = Cable("W5", cores=["BK"], ends=(PANEL, FIELD))\n'
W6 = 'W6 = Cable("W6", cores=["BK", "GN/YE"], ends=(PANEL, FIELD))\n'
W7 = 'W7 = Cable("W7", cores=80, ends=(PANEL, FIELD))\n'

# A span of the outputs of a card beside a breaker of three poles, which the capsules of a sheet
# with no cable must leave as they are: each pole on a line of its own.
SPAN_AND_POLES = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Group, Through

class Card(Device):
    drawn_as = "block"
    a = Through("V", "A")
    b = Through("V", "B")
    outs = Group("a", "b", common="V")

P, N1 = Rail.supply("P", "N1")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    K1 = Card("K1").pin("V", P)
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    CB1 = Breaker("CB1", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("One"):
    with power(L1, L2, L3):
        with wire(CB1): load(MTR1)
    with power(P, ret=N1):
        with wire(K1.a): load(R1)
        with wire(K1.b): load(R2)
"""

# Each drawing names its cases in the module docstring's words.
DRAWINGS = {
    "four cores on rows that follow each other": pages.cables(
        W1, pages.cable_rows("W1", ["BK", "WH", "RD", "GN"])
    ),
    "three cores split by a row of a relay": pages.cables(
        W3,
        pages.cable_rows("W3", ["BK", "WH"])
        + "        load(R9)\n"
        + pages.cable_rows("W3", ["RD"], first=3),
    ),
    "a shielded cable with no drain row": pages.cables(W2, pages.cable_rows("W2", ["WH", "BK"])),
    "two of four cores, and two spares": pages.cables(W1, pages.cable_rows("W1", ["BK", "WH"])),
    "a cable of one core": pages.cables(W5, pages.cable_rows("W5", ["BK"])),
    "a cable of 32 cores on 30 rows": pages.long_cable(30),
    "a spare core with a long marking": pages.cables(W6, pages.cable_rows("W6", ["BK"])),
    "more spare cores than a sheet holds": pages.cables(W7, pages.cable_rows("W7", ["1"])),
    "a span beside a breaker of three poles": SPAN_AND_POLES,
}

# A sensor on a cordset, a sensor on an extension and a receptacle, and a switch wired to the
# terminals of a ZIPLink module that a ZIPLink cable joins to the PLC card.
PLUGS = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import *

class Prox18(Sensor, connector=M12_4):
    part = "PROX18"
class M12Cord(Cordset, connector=M12_4):
    part = "CD12"
class M12Ext(Extension, connector=M12_4):
    part = "EXT12"
class M12Receptacle(Cordset, connector=M12_4):
    part = "RCPT12"

MAIN, MACH = Location("Main"), Location("Machine")
P, N = Rail.supply("P", "N")
PE = Rail.earth("PE")
SPARE = ("X5", "X6", "X7", "X8", "V1", "Y1", "Y2", "Y3", "Y4", "V2")
with MAIN:
    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE).spare("ETH", "24vdc", "0V", *SPARE)
    PLC1.spare("Y5", "Y6", "C0", "C2", "X4")
    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])
    RCPT = M12Receptacle()
with MACH:
    LS1 = LimitSwitch("LS1")
    PX1 = Prox18("PX1", "Part").mount(M12Cord())
    PX2 = Prox18("PX2", "Part").mount([M12Ext(), RCPT])
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1.no): sense(PLC1.x[1])
        with wire(PX1): sense(PLC1.x[2])
        with wire(PX2): sense(PLC1.x[3])
    PLC1.pin("C1", N)
"""


def built_of(tmp_path: Path, name: str) -> BuiltProject:
    """Return the build of the drawing *name* of `DRAWINGS`, which has no error."""
    built = build_text(tmp_path, DRAWINGS[name], "panel.py")[1]
    assert [f.code for f in built.findings if f.level == "error"] == []
    return built


def sheet_grid(built: BuiltProject) -> Grid:
    """Return the grid of the one ladder sheet of *built*."""
    (sheet,) = ladders(built)
    return grid(built, sheet)


def of(found: Grid, tag: str) -> list[Glyph]:
    """Return the glyphs of *found* that draw a core of the cable *tag*, from the top down."""
    return sorted(
        (g for g in found.glyphs if g.device == tag and g.kind in ("core", "derived", "end")),
        key=lambda g: g.track,
    )


def texts_of(item: Scene | Group) -> list[Text]:
    """Return each text that *item* draws, in the groups inside it too."""
    found: list[Text] = []
    for each in item.items:
        if isinstance(each, Text):
            found.append(each)
        elif isinstance(each, Group):
            found += texts_of(each)
    return found


def drawn(item: Scene | Group) -> list[str]:
    """Return each text that *item* draws, in the groups inside it too."""
    found: list[str] = []
    for each in item.items:
        if isinstance(each, Text):
            found.append(each.text)
        elif isinstance(each, Group):
            found += drawn(each)
    return found


def printed(found: Package, label: str | None = None) -> list[str]:
    """Return each text that the rows of the pages of *found* print, or of the page *label*."""
    return [
        entry.text
        for page in found.pages
        if label is None or page.label == label
        for entry in page.placed.entries
        if entry.text
    ]


@pytest.mark.parametrize("name", sorted(DRAWINGS))
def test_each_cable_drawing_composes_and_draws_as_pages_that_check_clean(
    tmp_path: Path, name: str
) -> None:
    built = built_of(tmp_path, name)
    assert problems(built, removals=False) == []
    for preset, style in STYLES.items():
        whole = package(built, style)
        assert [f.code for f in whole.findings if f.level == "error"] == []
        for sheet in ladders(built):
            grids = [page.placed.grid for page in whole.pages if page.number == sheet.number]
            assert check_pages(grids, built, sheet) == []
        assert page_checks.package_faults(built, whole, style) == [], preset


def test_cores_on_rows_that_follow_each_other_stand_in_one_capsule(tmp_path: Path) -> None:
    built = built_of(tmp_path, "four cores on rows that follow each other")
    (capsule,) = of(sheet_grid(built), "W1")
    assert (capsule.symbol, capsule.lines, capsule.spares) == ("cable", 4, ())
    assert [w for w, _ in capsule.pins] == ["BK", "WH", "RD", "GN"]
    texts = printed(package(built))
    # The tag over the capsule, the description under it, and the color of each core.
    for text in ("W1", "4C 16 AWG", "BK", "WH", "RD", "GN"):
        assert texts.count(text) == 1, text


def test_a_split_cable_has_a_capsule_for_each_run_and_crosses_no_other_row(
    tmp_path: Path,
) -> None:
    built = built_of(tmp_path, "three cores split by a row of a relay")
    found = sheet_grid(built)
    first, second = of(found, "W3")
    assert ([w for w, _ in first.pins], [w for w, _ in second.pins]) == (["BK", "WH"], ["RD"])
    assert (first.symbol, second.symbol) == ("cable", "cable")
    # The row of R9 stands between the runs, and no capsule reaches it.
    (r9,) = [g for g in found.glyphs if g.device == "R9"]
    held = {track for g in (first, second) for track, _ in cells_of(g)}
    assert r9.track not in held
    assert first.track < r9.track < second.track
    # Each capsule prints the tag.
    assert printed(package(built)).count("W3") == 2


def test_a_shielded_cable_has_a_dashed_capsule_and_no_drain_that_no_row_states(
    tmp_path: Path,
) -> None:
    """Sam: "Yeah I think it should only draw what the build states."."""
    built = built_of(tmp_path, "a shielded cable with no drain row")
    found = sheet_grid(built)
    (capsule,) = of(found, "W2")
    assert capsule.symbol == "shielded_cable"
    plain = build_text(
        tmp_path, DRAWINGS["a shielded cable with no drain row"].replace(", shield=PANEL", "")
    )[1]
    unshielded = sheet_grid(plain)
    # The shield changes the symbol and nothing else: no glyph, no line, no stub, no earth.
    assert found.cells == unshielded.cells
    assert found.stubs == unshielded.stubs == ()
    assert [replace(g, symbol="cable") if g is capsule else g for g in found.glyphs] == list(
        unshielded.glyphs
    )
    index = found.glyphs.index(capsule)
    for each, dashed in ((built, True), (plain, False)):
        (page,) = package(each).pages
        assert page.placed.grid.glyphs[index].device == "W2"
        links = [s for s in page.placed.glyphs[index].shapes if s.role == "link"]
        # The dashed capsule: two sides and a half circle at each end.
        assert Counter(type(s) for s in links) == ({Line: 2, Arc: 2} if dashed else {})
        assert all(s.x1 == s.x2 or s.y1 == s.y2 for s in links if isinstance(s, Line))


def test_a_drain_that_a_row_states_is_drawn_as_a_core(tmp_path: Path) -> None:
    text = pages.cables(
        W2.replace('["WH", "BK"]', '["WH", "BK", "DRN"]'),
        pages.cable_rows("W2", ["WH", "BK"]) + "    with power(PE): feed(W2.DRN)\n",
    )
    built = build_text(tmp_path, text, "panel.py")[1]
    assert problems(built, removals=False) == []
    found = sheet_grid(built)
    # The drain ends the row from PE, which follows the block of the other two cores.
    first, drain = of(found, "W2")
    assert ([w for w, _ in first.pins], [w for w, _ in drain.pins]) == (["WH", "BK"], ["DRN"])
    assert (first.symbol, drain.symbol, drain.kind) == ("shielded_cable", "shielded_cable", "end")


COLORED = """\
from ferrule import *
from ferrule.hardware.generic import *
PANEL, FIELD = Location("Panel"), Location("Field")
with PANEL:
    P, N = Rail.supply("P", neutral="N", volts="24vdc")
    R1, R2, R3 = (ControlRelay(f"R{n}").spare("contact") for n in (1, 2, 3))
with FIELD:
    LS1, LS2, LS3 = LimitSwitch("LS1"), LimitSwitch("LS2"), LimitSwitch("LS3")
W1 = Cable("W1", cores=3, colors=["BK", "WH", "RD"], ends=(PANEL, FIELD)).spare(3)
W2 = Cable("W2", cores=1, colors=["BU"], ends=(PANEL, FIELD))
with Sheet("S"), power(P, ret=N):
    with wire(W1[1], LS1.no): load(R1)
    with wire(W1[2], LS2.no): load(R2)
    with wire(W2[1], LS3.no): load(R3)
"""


@pytest.mark.parametrize("preset", STYLES)
def test_a_core_with_a_color_prints_both_and_only_a_core_with_no_oval_has_a_slash(
    tmp_path: Path, preset: str
) -> None:
    """Sam: "Drop the slash inside ovals"."""
    built = build_text(tmp_path, COLORED, "panel.py")[1]
    found = package(built, STYLES[preset])
    texts = printed(found)
    # The last one is a core drawn alone, which prints its color too.
    for text in ("1 BK", "2 WH", "3 RD", "1 BU"):
        assert texts.count(text) == 1, texts
    (page,) = found.pages
    slashes = {
        glyph.device: [
            s for s in sym.shapes if isinstance(s, Line) and s.x1 != s.x2 and s.y1 != s.y2
        ]
        for glyph, sym in zip(page.placed.grid.glyphs, page.placed.glyphs, strict=True)
        if glyph.device in ("W1", "W2")
    }
    assert {tag: len(lines) for tag, lines in slashes.items()} == {"W1": 0, "W2": 1}


def test_a_spare_core_is_a_stub_that_ends_in_spare(tmp_path: Path) -> None:
    built = built_of(tmp_path, "two of four cores, and two spares")
    found = sheet_grid(built)
    (capsule,) = of(found, "W1")
    # The two cores and the two spares are the four lines of one capsule. Each spare has a
    # track of its own under the cores, so no spare stands where another row's line is.
    assert (capsule.lines, capsule.parts[2:], capsule.spares) == (4, ("RD", "GN"), ("RD", "GN"))
    index = found.glyphs.index(capsule)
    for line in (2, 3):
        track = capsule.track + line
        assert found.cells[track, capsule.column] == Cell("screw", "", glyph=index, line=line)
        row = [c for (t, _), c in found.cells.items() if t == track]
        assert all(not (set(c.sides) & {"E", "W"}) for c in row)
    texts = printed(package(built))
    assert texts.count("spare") == 2
    for text in ("BK", "WH", "RD", "GN"):
        assert texts.count(text) == 1, text
    # Each spare is a line of the symbol, with a pin at its end that no cell joins.
    (page,) = package(built).pages
    sym = page.placed.glyphs[page.placed.grid.glyphs.index(capsule)]
    spares = [p for p in sym.pins if p.name == "spare"]
    assert [p.line for p in spares] == [2, 3]


@pytest.mark.parametrize("preset", STYLES)
def test_the_check_of_a_spare_core_finds_a_line_that_runs_into_its_stub(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, preset: str
) -> None:
    """The check reads the stub along the lines of the page, so it works on both pages."""
    built = built_of(tmp_path, "two of four cores, and two spares")
    found = package(built, STYLES[preset])
    assert page_checks.spare_faults(found) == []
    (page,) = found.pages
    put = page.placed
    (index,) = [i for i, g in enumerate(put.grid.glyphs) if g.spares]
    end = next(p for p in put.glyphs[index].pins if p.name == "spare")
    along, across = put.flow.along(end.x, end.y), put.flow.across(end.x, end.y)

    def says(start: float, beside: float) -> list[str]:
        """Return the faults of the page with one more line, from *start* to 40 pt further on."""
        x, y = put.xy(along + start, across + beside)
        more = (Box(x, y, *put.xy(40, 0)), None, (0, 0))
        monkeypatch.setattr(page_checks, "wires", lambda placed: [*wires(placed), more])
        return page_checks.spare_faults(found)

    # A line that meets the end of the stub, and one that runs over the stub from behind it.
    for start in (0, -41):
        (fault,) = says(start, 0)
        assert "runs into the stub of a spare core of W1" in fault
    # A line past the end of the stub, and a line on a track beside it.
    assert says(3, 0) == []
    assert says(0, 3) == []


def test_spare_stands_past_the_longest_spare_marking(tmp_path: Path) -> None:
    built = built_of(tmp_path, "a spare core with a long marking")
    (capsule,) = of(sheet_grid(built), "W6")
    assert capsule.spares == ("GN/YE",)
    for preset, style in STYLES.items():
        found = package(built, style)
        (page,) = found.pages
        words = ("GN/YE", "spare")
        texts = {t.text: t for t in texts_of(draw(built, page)) if t.text in words}
        marking, word = (texts[k] for k in words)
        first = text_box(marking.x, marking.y, marking.text, marking.role, marking.anchor, style)
        last = text_box(word.x, word.y, word.text, word.role, word.anchor, style)
        _, end, *_ = page.placed.flow.spans(first)
        start, *_ = page.placed.flow.spans(last)
        assert start >= end, preset


def test_spares_that_a_sheet_cannot_hold_go_on_to_the_next_sheet_with_a_warning(
    tmp_path: Path,
) -> None:
    built = built_of(tmp_path, "more spare cores than a sheet holds")
    found = package(built)
    assert len(found.pages) > 1
    spares = [s for page in found.pages for g in of(page.placed.grid, "W7") for s in g.spares]
    assert spares == [str(n) for n in range(2, 81)]
    (warning,) = [f for f in found.findings if f.code == "cable-spares-split"]
    assert warning.level == "warning"
    assert "start the rows of W7 nearer the top of a sheet" in warning.hint
    assert [f.code for f in found.findings] == ["cable-spares-split"]


def test_the_capsules_leave_the_lines_of_a_part_of_several_poles_as_they_are(
    tmp_path: Path,
) -> None:
    """A part of several poles keeps one line for each pole when a span stands on the sheet too."""
    built = built_of(tmp_path, "a span beside a breaker of three poles")
    found = sheet_grid(built)
    for tag in ("CB1", "MTR1"):
        (index,) = [i for i, g in enumerate(found.glyphs) if g.device == tag]
        lines = sorted(c.line or 0 for c in found.cells.values() if c.glyph == index)
        assert lines == [0, 1, 2], tag


def test_no_text_of_a_cable_drawing_stands_on_another(tmp_path: Path) -> None:
    """The `us` preset gives no crowded warning on any drawing of a cable.

    `tests/test_label_room.py` checks these drawings in every style.
    """
    for name, text in {**DRAWINGS, **GOOD}.items():
        built = build_text(tmp_path, text, "panel.py")[1]
        crowded = [f.problem for f in package(built).findings if f.code == "page-crowded"]
        assert crowded == [], name


def test_a_cable_drawn_once_with_no_spare_is_a_lone_core(tmp_path: Path) -> None:
    built = built_of(tmp_path, "a cable of one core")
    (core,) = of(sheet_grid(built), "W5")
    assert (core.symbol, core.parts) == ("core", ())
    # The marking prints as one text, the tag and the core, as a terminal prints its screw.
    (page,) = package(built).pages
    texts = drawn(draw(built, page))
    assert texts.count("W5-BK") == 1 and "W5" not in texts and "BK" not in texts


def test_the_cut_splits_a_capsule_where_a_page_ends_and_each_piece_prints_the_tag(
    tmp_path: Path,
) -> None:
    built = built_of(tmp_path, "a cable of 32 cores on 30 rows")
    found = package(built)
    labels = [page.label for page in found.pages]
    assert len(labels) > 1
    drawn: list[str] = []
    for page in found.pages:
        pieces = of(page.placed.grid, "W1")
        assert len(pieces) == 1, page.label
        (piece,) = pieces
        assert piece.symbol == "cable"
        drawn += [w for w, _ in piece.pins if w]
        assert printed(found, page.label).count("W1") == 1, page.label
    assert drawn == [str(n) for n in range(1, 31)]
    # The spares stand at the end of the cable, on the last page.
    spares = [g.spares for page in found.pages for g in of(page.placed.grid, "W1")]
    assert spares[-1] == ("31", "32") and set(spares[:-1]) == {()}


def plugs_of(built: BuiltProject, tag: str) -> tuple[tuple[str, int, int], ...]:
    """Return what the glyph of *tag* says about the plugs at its pins."""
    (found,) = [g for g in sheet_grid(built).glyphs if g.device == tag and g.cable is None]
    return found.plugs


def chevrons(found: Package, tag: str, style: Style) -> int:
    """Return how many chevrons the symbol of *tag* draws on the pages of *found*.

    A chevron is a shape that the symbol draws with its plugs and not without them.
    """
    held = [
        (page, i)
        for page in found.pages
        for i, g in enumerate(page.placed.grid.glyphs)
        if g.device == tag and g.cable is None
    ]
    assert held
    added = 0
    for page, index in held:
        glyph = page.placed.grid.glyphs[index]
        bare = symbol(replace(glyph, plugs=()), style)
        more = page.placed.glyphs[index].shapes[len(bare.shapes) :]
        assert all(isinstance(s, Polyline) for s in more)
        added += len(more)
    return added


def test_a_pin_has_a_chevron_for_each_molded_plug_that_its_lead_meets(tmp_path: Path) -> None:
    """A lead through cordsets draws chevrons at the device's pin, and no core.

    Sam ruled on 2026-12-18 that the molded connector leaves no doubt
    which lead is which. So a cordset, an extension and a receptacle draw
    no capsule. Each lead prints its connector pin and its color, such as
    "4 BK", the Return lead too. A spare lead of a cordset prints in a note
    under the sensor, "WH spare".
    """
    built = build_text(tmp_path, PLUGS, "panel.py")[1]
    assert [f.code for f in built.findings if f.level == "error"] == []
    assert problems(built, removals=False) == []
    found = sheet_grid(built)
    assert [g for g in found.glyphs if g.cable in ("M12Cord", "M12Ext", "M12Receptacle")] == []
    # The cordset meets the sensor at one plug, and so does each lead, the return too.
    assert plugs_of(built, "PX1") == (("in", 0, 1), ("out", 0, 1), ("return", 0, 1))
    # The extension meets the sensor, and its own plug meets the receptacle at the bulkhead.
    assert plugs_of(built, "PX2") == (("in", 0, 2), ("out", 0, 2), ("return", 0, 2))
    # The switch has no plug, and the card meets the ZIPLink cable at a terminal block.
    assert plugs_of(built, "LS1") == ()
    assert plugs_of(built, "PLC1") == ()
    notes = {g.device: g.notes for g in found.glyphs if g.notes}
    assert notes == {"PX1": ("WH spare",), "PX2": ("WH spare",)}
    for preset, style in STYLES.items():
        drawn_pages = package(built, style)
        assert page_checks.package_faults(built, drawn_pages, style) == [], preset
        # A chevron at each of the three pins of PX1, and two at each pin of PX2.
        assert (chevrons(drawn_pages, "PX1", style), chevrons(drawn_pages, "PX2", style)) == (3, 6)
        assert (chevrons(drawn_pages, "LS1", style), chevrons(drawn_pages, "PLC1", style)) == (0, 0)
        texts = printed(drawn_pages)
        assert {"1 BN", "4 BK", "3 BU", "WH spare"} <= set(texts)


def test_a_ziplink_cable_draws_each_of_its_pins_joined(tmp_path: Path) -> None:
    """A ZIPLink cable draws as a field cable does, with every pin joined.

    A card's pin in a ZIPLink cable draws the cable's core, and then the
    module's terminal that the wire lands on, with no chevron. Sam ruled on
    2026-12-18 that a ZIPLink cable is plugged in at both ends. So each pin
    of the cable that no row draws stands on a row of its own, under the
    capsule, joined to its module terminal and to the card's pin, with no
    "spare" stub. The card's pins join the box of the card above them. The
    common C1 has a `.pin()` to the rail N, so its terminal has the rail's
    name.
    """
    built = build_text(tmp_path, PLUGS, "panel.py")[1]
    found = sheet_grid(built)
    (capsule,) = [g for g in found.glyphs if g.cable == "ZL_C0_CBL20"]
    pins = tuple(f"P1-{n}" for n in (2, 3, 4, 1, *range(5, 21)))
    assert (capsule.device, capsule.symbol, capsule.parts, capsule.spares) == (
        "ZL1",
        "cable",
        pins,
        (),
    )
    assert (capsule.description, capsule.plugs) == ("ZL-C0-CBL20", ())
    terminals = [
        (g.track, g.column) for g in found.glyphs if g.device == "ZL1" and g.symbol == "terminal"
    ]
    assert terminals == [(track, capsule.column - 2) for track in range(1, 21)]
    (card,) = [g for g in found.glyphs if g.device == "PLC1"]
    # P1-11 leads to the module's terminal 16, and the card leaves it free.
    assert [w for w, _ in card.pins] == [
        "X1", "X2", "X3", "C1", "X4", "C2", "X5", "X6", "X7", "X8", None,
        "V1", "Y1", "Y2", "Y3", "Y4", "V2", "Y5", "Y6", "C0",
    ]  # fmt: skip
    assert (card.track, card.column) == (1, capsule.column + 2)
    # The first stands as a row does, and the others stand close under it. Each
    # is a row of its own, so the cut can end a page between two pins.
    kinds = [found.tracks[track].kind for track in range(4, 21)]
    assert kinds == ["row", *["close"] * 16]
    assert {r.track for r in found.ranges if r.kind == "row"} >= set(range(4, 21))
    # A free pin's line is a tie of mounting, and no wire runs on it. It is on the point
    # of the card's pin, or of the module's terminal where the card leaves the pin free.
    on = {pin: point.id for point in built.points for pin in point.pins}
    for track in range(4, 21):
        stop = capsule.column if track == 11 else capsule.column + 2
        port = found.cells[track, capsule.column].w
        assert port is not None and port.pin is not None, track
        point = on[port.pin]
        assert point is not None, track
        links = [found.cells[track, c].east for c in range(capsule.column - 2, stop)]
        assert links == [Link(point)] * len(links), track
    names = [
        (g.kind, g.text, g.track, g.column)
        for g in found.glyphs
        if g.kind == "rail" and g.track in range(4, 21)
    ]
    assert names == [("rail", "N", 4, capsule.column - 3)]


# ── Every pin of a drawn ZIPLink ──────────────────────────────────────

PANEL = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    PLC1 = C0_10DD2E_D("PLC1")
    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])
    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
"""
S = 'with Sheet("S"):\n    with power(P, ret=N1):\n'
T = 'with Sheet("T"):\n    with power(P, ret=N1):\n'
INPUT = "        with wire(LS1.no): sense(PLC1.x[1])\n"

# Each drawing wires some positions of a ZIPLink another way than by a row that names the card.
WIRED = {
    "a common on a .pin()": S + INPUT + '    PLC1.pin("C1", N1)\n',
    "the last position on a .pin()": S + INPUT + '    PLC1.pin("C0", N1)\n',
    "positions on both commons of the outputs": (
        S + INPUT + '    PLC1.pin("C1", N1).pin("V1", P).pin("V2", P)\n'
    ),
    "a pinned common under an output": (
        S + "        with wire(PLC1.y[1]): load(R1)\n" + '    PLC1.pin("C1", N1)\n'
    ),
    "a pin on the point of a row": (
        S + "        with wire(LS1.no) as A: sense(PLC1.x[1])\n" + '    PLC1.pin("X2", A)\n'
    ),
    "a pin on the point of a row that nothing ends": (
        S + INPUT + "        with wire(LS2.no) as A: ...\n" + '    PLC1.pin("X2", A)\n'
    ),
    "a pin on the point of a row of another sheet": (
        S + INPUT + T + "        with wire(LS2.no) as A: ...\n" + '    PLC1.pin("X2", A)\n'
    ),
    "a row from a terminal of the module only": (
        S + INPUT + "        with wire(ZL1.Y1): load(R1)\n" + '    PLC1.pin("V1", P)\n'
    ),
    "rows that name the module's terminal and then the card": (
        S
        + "        with wire(LS1.no, ZL1.X2): sense(PLC1.x[2])\n"
        + "        with wire(PLC1.y[1], ZL1.Y1): load(R1)\n"
    ),
    "a sheet with a terminal only, then a sheet with cores": (
        S
        + "        with wire(ZL1.V1): load(R1)\n"
        + T
        + INPUT
        + "        with wire(PLC1.y[1]): load(R2)\n"
    ),
    "a common that rows of two sheets share": (
        S
        + "        with wire(PLC1.y[1]): load(R1)\n"
        + T
        + "        with wire(PLC1.y[2]): load(R2)\n"
    ),
    "a sheet with a terminal only, then a sheet that leaves it free": (
        S + "        with wire(ZL1.V1): load(R1)\n" + T + INPUT
    ),
}


def grids_of(built: BuiltProject) -> list[Grid]:
    return [grid(built, sheet) for sheet in ladders(built)]


def cores_on(found: Grid) -> list[str]:
    """Return the name of each pin of a ZIPLink cable that *found* draws, from the top."""
    return [
        cell.w.pin.pin
        for _, cell in sorted(found.cells.items())
        if cell.glyph is not None
        and found.glyphs[cell.glyph].cable is not None
        and cell.w is not None
        and isinstance(cell.w.pin, PinId)
    ]


@pytest.mark.parametrize("name", WIRED)
def test_every_pin_of_a_drawn_ziplink_is_on_a_page(tmp_path: Path, name: str) -> None:
    """Each pin of the cable is drawn, whichever way the drawing wires its position."""
    built = build_text(tmp_path, PANEL + WIRED[name], "panel.py")[1]
    assert problems(built, removals=False) == []
    every = {core for found in grids_of(built) for core in cores_on(found)}
    assert every == {f"P1-{n}" for n in range(1, 21)}
    for preset, style in STYLES.items():
        found = package(built, style)
        assert [f.concise() for f in found.findings if f.code == "page-crowded"] == [], preset
        assert page_checks.package_faults(built, found, style) == [], preset
        assert premade_rules([page.placed.grid for page in found.pages], built) == [], preset


def test_a_row_with_a_mistake_draws_its_pin_once() -> None:
    """The load is no load, so no wire ends at Y1, and the row still draws its pin of the cable."""
    rows = "        with wire(PLC1.y[1]): load(R1.contact)\n"
    built = ferrule.build(_record(PANEL + S + rows))
    assert "wrong-verb" in {f.code for f in built.findings}
    (found,) = grids_of(built)
    assert sorted(cores_on(found)) == sorted(f"P1-{n}" for n in range(1, 21))
    assert premade_rules([found], built) == []
    assert premade_faults(found, built) == []


def test_a_sheet_draws_a_free_pin_only_with_a_core_of_the_cable(tmp_path: Path) -> None:
    """A sheet that draws only a terminal of the module draws no pin of the cable.

    A pin that the rows of two sheets draw, such as the common V1, stands
    on both, because the wire to it runs on both. Each free pin goes to the
    sheet of the nearest pin: P1-1 to P1-11 to the sheet of P1-12, and
    P1-15 to P1-20 to the sheet of P1-14. `tests/test_leftovers.py` tests
    that rule.
    """
    text = PANEL + WIRED["a sheet with a terminal only, then a sheet with cores"]
    first, second = grids_of(build_text(tmp_path, text, "panel.py")[1])
    assert (cores_on(first), len(cores_on(second))) == ([], 20)
    text = PANEL + WIRED["a common that rows of two sheets share"]
    first, second = grids_of(build_text(tmp_path, text, "two.py")[1])
    assert cores_on(first) == ["P1-12", "P1-13", *(f"P1-{n}" for n in range(1, 12))]
    assert cores_on(second) == ["P1-12", "P1-14", *(f"P1-{n}" for n in range(15, 21))]


def test_a_pinned_position_prints_the_point_that_it_is_wired_to(tmp_path: Path) -> None:
    """The name stands at the module's field side, as for a line that ends at another place."""

    def names(name: str) -> dict[str, str]:
        built = build_text(tmp_path, PANEL + WIRED[name], f"{len(name)}.py")[1]
        (found,) = grids_of(built)
        return {
            port.pin.marking: found.glyphs[side.glyph].text
            for (track, column), cell in found.cells.items()
            for port in cell.ports
            if isinstance(port.pin, TerminalId)
            for side in [found.cells.get((track, column - 1))]
            if side is not None and side.glyph is not None and side.token == "name"
        }

    assert names("a common on a .pin()") == {"C1": "N1"}
    assert names("positions on both commons of the outputs") == {"C1": "N1", "V1": "P", "V2": "P"}
    assert names("a pin on the point of a row") == {"X2": "LS1 14 / 1"}
    assert names("a pin on the point of a row that nothing ends") == {"X2": "LS2 14 / 2"}


def test_a_row_that_goes_on_at_a_free_pin_ends_at_the_name_of_its_point(tmp_path: Path) -> None:
    """The line does not end in the air. On another sheet than the free pin, it ends at an arrow."""

    def ends(name: str) -> list[tuple[str, str, str]]:
        """Return the sheet, the kind and the text of each name of a point."""
        built = build_text(tmp_path, PANEL + WIRED[name], f"{len(name)}.py")[1]
        return [
            (found.label, glyph.kind, glyph.text)
            for found in grids_of(built)
            for glyph in found.glyphs
            if glyph.kind in ("arrow", "point")
        ]

    assert ends("a pin on the point of a row that nothing ends") == [("2", "point", "A")]
    assert ends("a pin on the point of a row of another sheet") == [("3", "arrow", "A")]
    # The sense ends the row, so its line needs no name.
    assert ends("a pin on the point of a row") == []


def test_the_check_asks_for_the_far_end_in_the_name_at_a_free_pin(tmp_path: Path) -> None:
    """Only the free pin draws the wire, so its name says where the wire comes from."""
    text = PANEL + WIRED["a pin on the point of a row of another sheet"]
    built = build_text(tmp_path, text, "panel.py")[1]
    sheet = ladders(built)[0]
    found = grid(built, sheet)
    assert check(found, built, sheet) == []
    far = PinId("LS2", "14")
    at = next(a for a, c in found.cells.items() if c.w is not None and far in c.w.names)
    port = found.cells[at].w
    assert port is not None
    bare = replace(found.cells[at], w=replace(port, names=()))
    faults = check(replace(found, cells={**found.cells, at: bare}), built, sheet)
    assert [(f.kind, f.text) for f in faults] == [("undrawn", "LS2:14 in the name at ZL1:X2")]


def test_no_text_of_a_ziplink_stands_on_another_text(tmp_path: Path) -> None:
    """The pitch of the free pins comes from their texts, so no text is crowded."""
    texts = {f"shape {name}": drawing(SHAPES[name]) for name in SHAPES if "ZIPLink" in name}
    assert len(texts) >= 4
    texts |= {name: PANEL + rows for name, rows in WIRED.items()}
    for index, (name, text) in enumerate(texts.items()):
        built = build_text(tmp_path, text, f"panel{index}.py")[1]
        for preset, style in STYLES.items():
            found = package(built, style)
            assert [f.concise() for f in found.findings if f.code == "page-crowded"] == [], name
            assert [each for page in found.pages for each in overlaps(page.placed)] == [], name
            assert page_checks.tag_faults(built, found) == [], (name, preset)
            assert page_checks.pitch_faults(built, found) == [], (name, preset)


# The distance between two free pins in each style, in grid units of 0.1 inch. The lines of the
# iec preset stand side by side, so a pin takes the width of its marking. A turned marking reads
# along its line, and the pin then takes the width of its PLC address, which is level. With level
# lines, the iec preset prints the marking under the terminal, over the terminal of the next
# line.
PITCHES = {"us": 2, "iec": 3, "iec-level": 3, "iec, turned names": 3}
PITCHED = {**STYLES, "iec, turned names": reading(STYLES["iec"], pin=True)}


@pytest.mark.parametrize("preset", PITCHED)
def test_free_pins_stand_as_close_as_their_texts_allow(tmp_path: Path, preset: str) -> None:
    """The pitch comes from the texts, and a free pin with a name keeps it.

    The drawing has three pins with a `.pin()`, whose point names stand
    beside their terminals.
    """
    text = PANEL + WIRED["positions on both commons of the outputs"]
    built = build_text(tmp_path, text, "panel.py")[1]
    style = PITCHED[preset]
    page = package(built, style).pages[0]
    (run,) = page_checks.free_runs(built, page)
    assert len(run.pins) == 19
    tracks = [page.placed.tracks[track].at for track in run.pins]
    steps = {round((b - a) / style.grid, 6) for a, b in pairwise(tracks)}
    assert steps == {PITCHES[preset]}


@pytest.mark.parametrize("preset", PITCHED)
def test_the_rules_of_a_run_fire_on_a_broken_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, preset: str
) -> None:
    """A page with a wrong tag or a wrong pitch gives a sentence."""
    text = PANEL + WIRED["positions on both commons of the outputs"]
    built = build_text(tmp_path, text, "panel.py")[1]
    style = PITCHED[preset]

    def says(words: str, count: int) -> None:
        faults = page_checks.package_faults(built, package(built, style), style)
        assert [words in fault for fault in faults] == [True] * count, faults

    says("", 0)
    tags = layers._run_tags
    with monkeypatch.context() as patch:
        patch.setattr(layers, "_run_tags", lambda *grid: dict.fromkeys(tags(*grid), False))
        says("the free terminal ZL1:C1 on page 2 prints ['C1']", 1)
    with monkeypatch.context() as patch:
        patch.setattr(layers, "_run_tags", lambda *grid: dict.fromkeys(tags(*grid), True))
        patch.setattr(page_checks, "pitch_faults", lambda built, pages: [])
        says("the free terminal ZL1:", 18)
    fit = _Placer._fit_close
    for units, words in ((1, "stand too far apart"), (-1, "stand too close")):

        def wrong(
            placer: _Placer, laid: dict[int, list[_Laid]], sized: bool = False, units: int = units
        ) -> None:
            fit(placer, laid, sized)
            for t, close in enumerate(placer.close):
                # The run with the sizes of the columns is the last one for a page.
                if close and sized:
                    placer.above[t] += units * placer.st.grid

        with monkeypatch.context() as patch:
            patch.setattr(_Placer, "_fit_close", wrong)
            # The rounds of the placement would widen a pitch that is too small.
            patch.setattr(_Placer, "lacks", lambda *_: {})
            # Markings so close also stand on the line or the terminal of the next pin, and the
            # page says so. With level lines, the iec preset still leaves a little room there.
            crowded = [f for f in package(built, style).findings if f.code == "page-crowded"]
            assert bool(crowded) == (units < 0 and preset != "iec-level")
            # One sentence speaks for the cable when its pins take more room than they need.
            # With turned markings, one unit less is too close only where two pins that follow
            # each other both have an address, which is level.
            says(words, 1 if units > 0 else 9 if preset == "iec, turned names" else 18)
    # A stroke across each core of the capsule, longer than the room, reaches the next marking.
    found = package(built, style)
    faults = page_checks.pitch_faults(built, replace(found, pages=tuple(map(slashed, found.pages))))
    assert faults
    assert all("stand too close" in fault for fault in faults), faults


def slashed(page: Page) -> Page:
    """Return *page* with a stroke across each core in a capsule, which stops just before the next line."""
    put = page.placed
    flow = put.flow

    def crossed(sym: symbols.Symbol) -> symbols.Symbol:
        pins = [pin for pin in sym.pins if pin.name == "in"]
        lines = [flow.across(pin.x, pin.y) for pin in pins]
        reach = min(b - a for a, b in pairwise(lines)) - 0.1
        start, end, _, _ = flow.spans(sym.box)
        middle = (start + end) / 2
        ends = [(flow.xy(middle, y - reach), flow.xy(middle, y + reach)) for y in lines]
        return replace(sym, shapes=(*sym.shapes, *(Line(*a, *b, "detail") for a, b in ends)))

    glyphs = tuple(
        crossed(sym) if glyph.symbol == "cable" else sym
        for glyph, sym in zip(put.grid.glyphs, put.glyphs, strict=True)
    )
    return replace(page, placed=replace(put, glyphs=glyphs))


# Three switches more than the drawing of twelve has, and a long wire number. So all but the last
# symbols of the row fit on one page.
WIDE = (
    drawing(SHAPES["a row of twelve limit switches into an input on a ZIPLink"])
    .replace(
        "    PLC1 = ",
        '    LS13, LS14, LS15 = (LimitSwitch(f"LS{n}") for n in (13, 14, 15))\n    PLC1 = ',
        1,
    )
    .replace("LS12.no)", f'LS12.no("{"W" * 16}"), LS13.no, LS14.no, LS15.no)')
)


# An upright page holds fewer symbols along a line and more lines, so it cuts this row in two pages.
@pytest.mark.parametrize("preset", ["us", "iec-level"])
def test_a_cable_has_one_pitch_and_a_tag_where_a_cut_parts_its_terminals_from_its_cores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, preset: str
) -> None:
    """One page has the terminals, and the next has the cores and the card.

    Each rule reads the pages by what they draw of the free pins, so each
    fires on a page that holds only a part of the cable.
    """
    built = build_text(tmp_path, WIDE, "panel.py")[1]
    style = STYLES[preset]
    found = package(built, style)
    assert page_checks.package_faults(built, found, style) == []
    runs = {page.label: page_checks.free_runs(built, page) for page in found.pages}
    with_terminals = [
        label for label, each in runs.items() for run in each if any(run.pins.values())
    ]
    with_none = [
        label for label, each in runs.items() for run in each if label not in with_terminals
    ]
    assert len(with_terminals) == 1
    assert len(with_none) == 1
    tags = layers._run_tags
    with monkeypatch.context() as patch:
        patch.setattr(layers, "_run_tags", lambda *grid: dict.fromkeys(tags(*grid), False))
        (fault,) = page_checks.tag_faults(built, package(built, style))
        assert f"the free terminal ZL1:C1 on page {with_terminals[0]} prints ['C1']" in fault
    with monkeypatch.context() as patch:
        # Each page then takes its pitch from its own texts. In the us preset, the cores need as
        # much as the terminals do.
        patch.setattr(page_steps, "pitched", lambda found, *_: found)
        faults = page_checks.pitch_faults(built, package(built, style))
        assert ["more than one pitch" in fault for fault in faults] == [True] * (
            preset == "iec-level"
        )


@pytest.mark.parametrize(
    "name",
    [
        "a row that only names its point, for a free pin of a ZIPLink",
        "a row that only names its point, a sheet after the free pin of a ZIPLink",
        "a row that only names its point, for the return of a block",
    ],
)
def test_the_check_finds_a_row_whose_line_ends_in_the_air(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """A row's line that goes on elsewhere ends at a symbol or a name.

    A free pin of another sheet needs an arrow there, and the check asks for it too.
    """
    built = ferrule.build(_record(drawing((SHAPES | SHEETS)[name])))
    sheet = ladders(built)[-1]
    assert check(grid(built, sheet), built, sheet) == []
    goes_on = _Composer._goes_on

    def old(composer: _Composer, name: BuiltPointRef, row: BuiltRow) -> bool:
        return bool(row.body) and goes_on(composer, name, row)

    # Without the rule for a row with no body, nothing ends the row.
    monkeypatch.setattr(_Composer, "_goes_on", old)
    faults = check(grid(built, sheet), built, sheet)
    arrow = [("undrawn", "the arrow of LS2:14")] if name in SHEETS else []
    assert [(f.kind, f.text) for f in faults] == [
        *arrow,
        ("loose", "the line at LS2:14, which ends in the air"),
    ]


@pytest.mark.parametrize("name", SHEETS)
def test_what_stands_once_is_on_one_page_of_several_sheets(name: str) -> None:
    """Each spare core, each spare note and each free pin is on one page."""
    built = ferrule.build(_record(drawing(SHEETS[name])))
    assert problems(built) == []
    for preset, style in STYLES.items():
        found = package(built, style)
        pages = [page.placed.grid for page in found.pages]
        assert page_checks.package_faults(built, found, style) == [], preset
        assert premade_rules(pages, built) == [], preset
        assert spares_once(pages, built) == [], preset
        spares = [spare for page in pages for g in page.glyphs for spare in g.spares]
        notes = [note for page in pages for g in page.glyphs for note in g.notes]
        assert spares == (["RD", "GN"] if "field cable" in name else []), preset
        assert notes == (["WH spare"] if "cordset" in name else []), preset


def test_the_sheets_of_a_wire_are_the_ones_whose_rows_draw_it() -> None:
    """The sheet that draws a free pin is a fact of its own (`BuiltProject.free_pins`)."""
    text = SHEETS["a limit switch to a ZIPLink's terminal, a sheet after the free pins"]
    built = ferrule.build(_record(drawing(text)))
    (cable,) = built.free_pins
    assert (cable.tag, cable.type, cable.sheet, len(cable.pins)) == ("ZL1", "ZL_C0_CBL20", 2, 19)
    pins = {pin.terminal.marking: pin for pin in cable.pins if isinstance(pin.terminal, TerminalId)}
    sheets = {wire.id: wire.sheets for wire in built.wires}
    # A row of sheet 3 draws the wires at X2, and only the free pin draws the one at C1.
    assert {sheets[wire] for wire in pins["X2"].wires} == {(3,)}
    assert pins["X2"].alone == ()
    assert len(pins["C1"].alone) == 1
    assert pins["C1"].wires == pins["C1"].alone
    assert sheets[pins["C1"].alone[0]] == ()
    assert (pins["X3"].wires, pins["X3"].alone) == ((), ())


@pytest.mark.parametrize(("preset", "above"), [("us", 5), ("iec", 6), ("iec-level", 2)])
def test_a_page_that_ends_between_two_free_pins_gives_no_warning(
    tmp_path: Path, preset: str, above: int
) -> None:
    """The author wrote no row there, so no warning asks for a split of the block.

    The module's tag stands at the first free pin of each page, so each
    marking leads to its module.
    """
    names = range(11, 11 + above)
    switches = "".join(f'    LS{n} = LimitSwitch("LS{n}")\n' for n in names)
    relays = "".join(f'    R{n} = ControlRelay("R{n}").spare("contact")\n' for n in names)
    rows = "".join(f"        with wire(LS{n}.no): load(R{n})\n" for n in names)
    top = "    with power(P, ret=N):\n"
    text = PLUGS.replace("with MACH:\n", "with MACH:\n" + switches + relays)
    built = build_text(tmp_path, text.replace(top, top + rows), "panel.py")[1]
    style = STYLES[preset]
    found = package(built, style)
    # Sheet 3 is "Devices".
    assert [page.label for page in found.pages] == ["2", "2.1", "3"]
    assert found.findings == ()
    assert [len(page_checks.free_runs(built, page)) for page in found.pages] == [1, 1, 0]
    assert page_checks.package_faults(built, found, style) == []
    # Each page draws its part of the capsule with the cable's tag.
    capsules = [
        g.text for page in found.pages for g in page.placed.grid.glyphs if g.cable == "ZL_C0_CBL20"
    ]
    assert len(capsules) == 2 and len(set(capsules)) == 1
    assert premade_rules([page.placed.grid for page in found.pages], built) == []


def test_the_line_of_a_pin_that_the_card_leaves_free_ends_past_its_marking(tmp_path: Path) -> None:
    built = build_text(tmp_path, PANEL + WIRED["a common on a .pin()"], "panel.py")[1]
    for preset, style in STYLES.items():
        (page, *_) = package(built, style).pages
        (marking,) = [
            text for put in page.placed.puts for text in put.texts if text.text == "P1-11"
        ]
        box = text_box(marking.x, marking.y, "P1-11", "pin", style=style)
        (track,) = [
            at[0]
            for at, cell in page.placed.grid.cells.items()
            for port in cell.ports
            if port.pin == PinId("ZL1", "P1-11")
        ]
        flow = page.placed.flow
        ends = [flow.spans(line)[1] for line, _, at in wires(page.placed) if at[0] == track]
        assert max(ends) > flow.spans(box)[1], preset


def test_a_lead_of_a_pin_that_nothing_wires_is_no_spare() -> None:
    """The build reports the pin, and the note lists only the leads that no pin of the sensor is on."""
    rows = "    with power(P, ret=N1):\n        with wire(PX4.contact[1]): load(R1)\n"
    for text, notes in (
        (drawing(rows), []),
        (
            drawing(SHAPES["prox on a cordset into a contact, its output lead with no wire"]),
            ["WH spare"],
        ),
    ):
        built = ferrule.build(_record(text))
        assert "unconnected-pin" in {f.code for f in built.findings}
        found = grids_of(built)
        assert [note for each in found for g in each.glyphs for note in g.notes] == notes
        assert premade_rules(found, built) == []


# ── The rules fire ────────────────────────────────────────────────────


def changed(found: Grid, index: int, **fields: object) -> Grid:
    """Return *found* with *fields* of glyph *index* changed."""
    glyphs = list(found.glyphs)
    glyphs[index] = replace(glyphs[index], **fields)  # type: ignore[arg-type]
    return replace(found, glyphs=tuple(glyphs))


def test_each_rule_of_pre_made_cables_fires_on_a_broken_page(tmp_path: Path) -> None:
    """A page that breaks one part of the ruling gives a sentence (`premade_rules`)."""
    built = build_text(tmp_path, PLUGS, "panel.py")[1]
    found = sheet_grid(built)
    assert premade_rules([found], built) == []

    def index_of(test: Callable[[Glyph], bool]) -> int:
        return next(i for i, g in enumerate(found.glyphs) if test(g))

    def says(broken: Grid, words: str) -> None:
        faults = premade_rules([broken], built)
        assert any(words in fault for fault in faults), (words, faults)

    def without_cell(pin: PinId | TerminalId) -> Grid:
        at = next(a for a, c in found.cells.items() if any(p.pin == pin for p in c.ports))
        cell = replace(found.cells[at], w=Port(None, None), e=None)
        return replace(found, cells={**found.cells, at: cell})

    capsule = index_of(lambda g: g.cable == "ZL_C0_CBL20")
    sensor = index_of(lambda g: g.device == "PX1")
    name = index_of(lambda g: g.kind == "rail" and g.text == "N" and g.track == 4)
    # A pin that no page draws: one that nothing wires, one with a `.pin()`, and one of a row.
    says(without_cell(PinId("ZL1", "P1-7")), "draw the free pin ZL1:P1-7 0 times")
    says(without_cell(PinId("ZL1", "P1-1")), "draw the free pin ZL1:P1-1 0 times")
    says(without_cell(PinId("ZL1", "P1-2")), "draw the pin ZL1:P1-2")
    # No pin of the cable on any page, though the pages draw the card.
    bare = changed(found, capsule, cable=None)
    says(bare, "draw the free pin ZL1:P1-11 0 times")
    # A pin that two pages draw.
    faults = premade_rules([found, replace(found, label="3")], built)
    assert any("draw the free pin ZL1:P1-7 2 times" in fault for fault in faults), faults
    # A pin whose line misses the module's terminal.
    says(without_cell(TerminalId("ZL1", "X5")), "the free pin ZL1:P1-7 at track")
    # A pinned terminal with another name, and one with no name.
    says(changed(found, name, text="P"), "the terminal ZL1:C1")
    at = next(a for a, c in found.cells.items() if c.glyph == name)
    cut = {**found.cells, at: replace(found.cells[at], sides="")}
    beside = (at[0], at[1] + 1)
    cut[beside] = replace(cut[beside], sides="E")
    says(replace(found, cells=cut), "the terminal ZL1:C1")
    # A spare of a ZIPLink cable, and a core of a cordset.
    says(changed(found, capsule, spares=("P1-20",)), "has the spares")
    says(changed(found, capsule, cable="M12Cord"), "stands for a cable whose wire ends at its lead")
    # A chevron too many, and none.
    says(changed(found, sensor, plugs=(("in", 0, 2),)), "has the plugs")
    says(changed(found, sensor, plugs=()), "has the plugs")
    # A note that lists a wired lead, and no note.
    says(changed(found, sensor, notes=("BK, WH spare",)), "the notes of PX1")
    says(changed(found, sensor, notes=()), "the notes of PX1")


def test_a_lead_or_a_note_that_does_not_print_is_reported(tmp_path: Path) -> None:
    built = build_text(tmp_path, PLUGS, "panel.py")[1]
    found = package(built)
    assert page_checks.lead_faults(built, found) == []
    for text in ("1 BN", "3 BU", "WH spare"):
        (page, *rest) = found.pages
        entries = tuple(
            replace(entry, text="?") if entry.text == text else entry
            for entry in page.placed.entries
        )
        broken = replace(page, placed=replace(page.placed, entries=entries))
        faults = page_checks.lead_faults(built, replace(found, pages=(broken, *rest)))
        assert any(text in fault for fault in faults), (text, faults)


# A card whose channels have two pins each, on a ZIPLink cable, issue 432. The first field is
# the rest of the row of A1, and the second lists a thermocouple for each channel in use.
TWO_PIN_CARD = """\
from ferrule import *
from ferrule.device import Each
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
from ferrule.parts import *

P, N = Rail.supply("P", "N", volts="24vdc")

class Analog(PlcModule):
    part = "ANALOG"
    ch = Each()
    def define(self):
        pins = [f"IN{n}{sign}" for n in range(1, 11) for sign in "+-"]
        numbers = [str(n) for n in range(1, 21)]
        return super().define() | {
            **{f"ch[{n}]": Input(f"IN{n}+", f"IN{n}-", symbol="plc_analog_input") for n in range(1, 11)},
            "io": Attach(*pins, kind="click-20", plug=True, numbers=numbers),
        }

with Location("Panel"):
    A1 = Analog("A1")%s
    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), A1])
%s
with Sheet("Therm"):
"""


def two_pin_card(channels: Sequence[int], pinned: Sequence[int] = ()) -> str:
    """Return a drawing with a thermocouple on each of *channels*, and a `.pin()` to N on the plus of each of *pinned*."""
    wired = "".join(f'.pin("IN{n}+", N).spare("IN{n}-")' for n in pinned)
    free = [f'"IN{n}{s}"' for n in range(1, 11) if n not in {*channels, *pinned} for s in "+-"]
    wired += f".spare({', '.join(free)})" if free else ""
    tags = "\n".join(f'    TH{n} = Thermocouple("TH{n}")' for n in channels)
    rows = "".join(f"    with power(TH{n}): sense(A1.ch[{n}])\n" for n in channels)
    return TWO_PIN_CARD % (wired, tags) + rows


@pytest.mark.parametrize("way", sorted(WAYS))
@pytest.mark.parametrize(
    ("channels", "pinned"),
    [((1,), ()), ((5,), ()), ((10,), ()), ((4, 1), ()), ((3,), (9,)), (tuple(range(1, 11)), ())],
    ids=["first", "middle", "last", "two", "beside a pinned one", "all"],
)
def test_a_channel_of_two_pins_on_a_ziplink_draws_both_beside_the_free_pins(
    channels: tuple[int, ...], pinned: tuple[int, ...], way: str
) -> None:
    text = two_pin_card(channels, pinned)
    check_grid(text, WAYS[way])
    built = ferrule.build(_record(text))
    assert built.errors == []
    (sheet,) = ladders(built)
    card = [g for g in composed(built, sheet, WAYS[way]).glyphs if g.device == "A1"]
    # Each pin of the card is on one line, and each channel in use is drawn once.
    pins = [pin for g in card for pin, _ in g.pins]
    assert sorted(map(str, pins)) == sorted(f"IN{n}{s}" for n in range(1, 11) for s in "+-")
    # The channels of the rows are one box, with the free pins on its last lines.
    (box,) = [g for g in card if g.kind == "end"]
    assert box.parts[: 2 * len(channels)] == tuple(f"ch[{n}]" for n in channels for _ in "+-")


@pytest.mark.parametrize("way", sorted(WAYS))
def test_a_channel_of_two_pins_stands_in_one_box_with_the_inputs_above_it(way: str) -> None:
    inputs = [f"X{n}" for n in range(1, 5)]
    text = TWO_PIN_CARD.replace(
        'pins = [f"IN{n}{sign}" for n in range(1, 11)',
        f'pins = {inputs} + [f"IN{{n}}{{sign}}" for n in range(1, 9)',
    ).replace(
        'symbol="plc_analog_input") for n in range(1, 11)}',
        'symbol="plc_analog_input") for n in range(1, 9)},\n'
        '            **{f"x[{n}]": Input(f"X{n}", symbol="plc_input") for n in range(1, 5)}',
    )
    free = ["X3", "X4", *(f"IN{n}{s}" for n in range(1, 9) if n != 5 for s in "+-")]
    devices = (
        '    TH5 = Thermocouple("TH5")\n    LS1 = LimitSwitch("LS1")\n    LS2 = LimitSwitch("LS2")'
    )
    text = text % (f".spare(*{free})", devices) + (
        "    with power(P):\n"
        "        with wire(LS1.no): sense(A1.x[1])\n"
        "        with wire(LS2.no): sense(A1.x[2])\n"
        "    with power(TH5): sense(A1.ch[5])\n"
    )
    check_grid(text, WAYS[way])
    built = ferrule.build(_record(text))
    assert built.errors == []
    (sheet,) = ladders(built)
    (box,) = [g for g in composed(built, sheet, WAYS[way]).glyphs if g.device == "A1"]
    assert box.parts[:4] == ("x[1]", "x[2]", "ch[5]", "ch[5]")


def test_no_page_ends_between_the_two_pins_of_a_channel_in_the_box_of_its_card() -> None:
    built = ferrule.build(_record(two_pin_card([1])))
    (sheet,) = ladders(built)
    (box,) = [g for g in composed(built, sheet).glyphs if g.device == "A1"]
    assert box.parts[:4] == ("ch[1]", "ch[1]", "", "ch[2]")
    assert split(box, (box.track + 1,)) is None
    pieces = split(box, (box.track + 2,))
    assert pieces is not None
    assert [piece.lines for piece in pieces] == [2, 18]


# A card with a relay coil that returns through the card, on a ZIPLink cable, issue 434. The fields
# are more parts of B1, the devices before B1, the rest of the row of B1, and the rows.
RETURN_CARD = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
from ferrule.parts import *

P, N = Rail.supply("P", "N", volts="24vdc")

class Board(PlcModule):
    drawn_as, part = "block", "BOARD"
    def define(self):
        numbers = [str(n) for n in range(1, 21)]
        pins = ["V", "O1", "K2", "K1", "K3", *(f"X{n}" for n in range(1, 16))]
        return super().define() | {
            "out": Through("V", "O1", symbol="plc_output", address="Y001"),
            **{f"x{n}": Input(f"X{n}", symbol="plc_input") for n in range(1, 16)},
            "k": Load("K1", Return("K2"), symbol="coil"),
            "m": %s,
            "io": Attach(*pins, kind="click-20", plug=True, numbers=numbers),
        }

with Location("Panel"):
%s    B1 = Board("B1").spare(*(f"X{n}" for n in range(1, 16)))%s
    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), B1])
with Sheet("Coils"):
%s"""
DEVICES = {
    "H1": '    H1 = Horn("H1")\n',
    "LS1": '    LS1 = LimitSwitch("LS1")\n',
    "TB": '    TB = Strip("TB", T=Terminals(1, wires=4))\n',
}
HORN = "        with wire(B1.out): load(H1)\n"


def return_card(rows: str, wired: str = "", second: str = 'Pin("K3")') -> str:
    """Return a drawing of *rows*, with *wired* on the row of B1 and *second* as its part on K3."""
    if "K3" in second and "Load" not in second:
        wired += '.spare("K3")'
    if "B1.out" not in rows:
        wired += '.spare("V", "O1")'
    named = "".join(line for tag, line in DEVICES.items() if tag in rows + wired)
    return RETURN_CARD % (second, named, wired, rows)


# The rows, and the rest of the row of B1.
RETURNS = {
    "the drawing of issue 434": (
        "    with power(P, ret=N):\n" + HORN + "        load(B1.k)\n",
        "",
    ),
    "above another load": ("    with power(P, ret=N):\n        load(B1.k)\n" + HORN, ""),
    "alone": ("    with power(P, ret=N):\n        load(B1.k)\n", ""),
    "fed by an output of the card": (
        "    with power(P, ret=N):\n        with wire(B1.out): load(B1.k)\n",
        "",
    ),
    "a pinned Return": ("    with power(P):\n        load(B1.k)\n", '.pin("K2", N)'),
    "an odd return": ("    with power(P):\n        load(B1.k)\n", '.pin("K2", And(LS1.no, N))'),
    "a terminal as ret=": (
        "    with power(N): feed(TB[1])\n    with power(P, ret=TB[1]):\n"
        + HORN
        + "        load(B1.k)\n",
        "",
    ),
}


@pytest.mark.parametrize("way", sorted(WAYS))
@pytest.mark.parametrize("name", RETURNS)
def test_a_return_pin_on_a_ziplink_draws_its_core_and_its_terminal_after_the_load(
    name: str, way: str
) -> None:
    text = return_card(*RETURNS[name])
    check_grid(text, WAYS[way])
    built = ferrule.build(_record(text))
    assert built.errors == []
    assert list(package(built, WAYS[way]).findings) == built.findings
    (sheet,) = ladders(built)
    found = composed(built, sheet, WAYS[way])
    (load,) = [g for g in found.glyphs if (g.device, g.part) == ("B1", "k") and g.kind == "end"]
    # What the line of the coil runs through after it: the core of K2, then the module's terminal.
    after = [
        cell.w.pin
        for (track, column), cell in sorted(found.cells.items())
        if track == load.track and column > load.column and cell.w is not None
    ]
    assert after[:2] == [PinId("ZL1", "P1-3"), TerminalId("ZL1", "K2")]


@pytest.mark.parametrize("between", ["", HORN], ids=["next to each other", "with a row between"])
@pytest.mark.parametrize("wired", ["", '.pin("K2", And(LS1.no, N))'], ids=["ret=", "an odd return"])
@pytest.mark.parametrize("way", sorted(WAYS))
def test_two_coils_that_share_a_return_pin_join_before_its_one_core(
    way: str, wired: str, between: str
) -> None:
    head = "    with power(P):\n" if wired and not between else "    with power(P, ret=N):\n"
    rows = f"{head}        load(B1.k)\n{between}        load(B1.m)\n"
    text = return_card(rows, wired, 'Load("K3", Return("K2"), symbol="coil")')
    check_grid(text, WAYS[way])
    built = ferrule.build(_record(text))
    assert built.errors == []
    assert list(package(built, WAYS[way]).findings) == built.findings
    (sheet,) = ladders(built)
    found = composed(built, sheet, WAYS[way])
    ports = [cell.w.pin for cell in found.cells.values() if cell.w is not None]
    once = [PinId("ZL1", "P1-3"), TerminalId("ZL1", "K2"), *([PinId("LS1", "13")] if wired else [])]
    assert [ports.count(pin) for pin in once] == [1] * len(once)


def test_a_return_pin_with_no_wire_still_draws_its_core() -> None:
    """The build reports the pin, and the page has no fault of its own."""
    built = ferrule.build(_record(return_card("    with power(P):\n        load(B1.k)\n")))
    assert [f.code for f in built.errors] == ["unconnected-pin"]
    (sheet,) = ladders(built)
    assert check(composed(built, sheet), built, sheet) == []
