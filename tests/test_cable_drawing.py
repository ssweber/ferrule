"""How a page draws a cable and a molded plug (decisions #229).

The cores of a cable on rows that follow each other stand in one capsule,
in one lane, with a slash and the marking of each core. The capsule prints
the cable's tag over it, with the description under the tag. A cable split
over rows that do not follow each other has a capsule for each run. A
cable that a sheet draws once, with no spare, is a lone core. A shielded
cable's capsule is dashed, and the page draws no drain that no row states.
A spare core is a stub that ends "NC". A pin that a molded plug meets has
a chevron for each plug. A cordset, an extension and a receptacle draw no
core: their molded plugs draw chevrons at the device's pin. A ZIPLink
cable draws as a field cable does, between a pin and the module terminal
where its wire lands, and each of its pins that carries no wire stands
joined to its terminal and to the card's pin (decisions #235). The rules
that hold on every composed drawing, that each run is one capsule, that
the cut splits a capsule only where a page ends, that the cores of a
pin's pre-made cables stand next to it, and Sam's ruling on pre-made
cables, are in `tests/once.py` (`uncabled`, `span_faults`, `pieces`,
`premade_faults`, `premade_rules`).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import page_checks
import page_drawings as pages
import pytest
from test_build import build_text
from test_cables import GOOD
from test_cut import check_pages
from test_grid import ladders, problems

from ferrule.built import BuiltProject
from ferrule.fonts import text_box
from ferrule.grid.cells import Cell, Glyph, Grid, Link, cells_of
from ferrule.grid.compose import grid
from ferrule.grid.page import Package, draw, package
from ferrule.grid.symbol import symbol
from ferrule.scene import Group, Line, Polyline, Scene, Text
from ferrule.style import PRESETS, Style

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
from ferrule.hardware.generic import *

class Card(Device):
    drawn_as = "block"
    a = Through("V", "A")
    b = Through("V", "B")
    outs = Group("a", "b", common="V")

P, N1 = Rail("P"), Rail("N1")
L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")
PE = Rail("PE", earth=True)
with Location("Main"):
    K1 = Card("K1").pin("V", P)
    R1 = ControlRelay("R1").unused("contact")
    R2 = ControlRelay("R2").unused("contact")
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
P, N, PE = Rail("P"), Rail("N"), Rail("PE", earth=True)
SPARE = ("X5", "X6", "X7", "X8", "V1", "Y1", "Y2", "Y3", "Y4", "V2")
with MAIN:
    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE).unused("ETH", "24vdc", "0V", *SPARE)
    PLC1.unused("Y5", "Y6", "C0", "C2", "X4")
    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])
    RCPT = M12Receptacle()
with MACH:
    LS1 = LimitSwitch("LS1")
    PX1 = Prox18("PX1", "Part").mount(M12Cord())
    PX2 = Prox18("PX2", "Part").mount([M12Ext(), RCPT])
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1): sense(PLC1.x[1])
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
    for preset in ("us", "iec"):
        style = PRESETS[preset]
        whole = package(built, style)
        assert [f.code for f in whole.findings if f.level == "error"] == []
        for sheet in ladders(built):
            grids = [page.placed.grid for page in whole.pages if page.number == sheet.number]
            assert check_pages(grids, built, sheet) == []
        assert page_checks.package_faults(built, whole, style) == []


def test_cores_on_rows_that_follow_each_other_stand_in_one_capsule(tmp_path: Path) -> None:
    built = built_of(tmp_path, "four cores on rows that follow each other")
    (capsule,) = of(sheet_grid(built), "W1")
    assert (capsule.symbol, capsule.lines, capsule.spares) == ("cable", 4, ())
    assert [w for w, _ in capsule.pins] == ["BK", "WH", "RD", "GN"]
    texts = printed(package(built))
    # The tag over the capsule, the description under it, and the colour of each core.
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
    """Sam: "Yeah I think it should only draw what the build states." (decisions #229)."""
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
        # The dashed capsule: two upright sides and an arc at each end.
        assert len(links) == (4 if dashed else 0)
        assert all(not isinstance(s, Line) or s.x1 == s.x2 for s in links)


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


def test_a_spare_core_is_a_stub_that_ends_nc(tmp_path: Path) -> None:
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
    assert texts.count("NC") == 2
    for text in ("BK", "WH", "RD", "GN"):
        assert texts.count(text) == 1, text
    # Each spare is a line of the symbol, with a pin at its end that no cell joins.
    (page,) = package(built).pages
    sym = page.placed.glyphs[page.placed.grid.glyphs.index(capsule)]
    spares = [p for p in sym.pins if p.name == "spare"]
    assert [p.line for p in spares] == [2, 3]


def test_nc_stands_past_the_longest_spare_marking(tmp_path: Path) -> None:
    built = built_of(tmp_path, "a spare core with a long marking")
    (capsule,) = of(sheet_grid(built), "W6")
    assert capsule.spares == ("GN/YE",)
    for preset in ("us", "iec"):
        style = PRESETS[preset]
        found = package(built, style)
        (page,) = found.pages
        texts = {t.text: t for t in texts_of(draw(built, page, style)) if t.text in ("GN/YE", "NC")}
        marking, nc = (texts[k] for k in ("GN/YE", "NC"))
        right = text_box(marking.x, marking.y, marking.text, marking.role, marking.anchor, style)
        left = text_box(nc.x, nc.y, nc.text, nc.role, nc.anchor, style)
        assert left.x >= right.x + right.w, preset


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
    """In the us preset, the only crowding on the drawings of cables is a part on the second line of a row.

    So no spare core, and no text of a capsule, stands on another text or symbol. The iec
    preset is left out: it prints the tag of a lone core over its line and the marking under
    it, as it prints a terminal, so the ends of rows that follow each other crowd there.
    """
    for name, text in {**DRAWINGS, **GOOD}.items():
        built = build_text(tmp_path, text, "panel.py")[1]
        crowded = [f.problem for f in package(built).findings if f.code == "page-crowded"]
        assert all("one line gap under another line" in each for each in crowded), name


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
    """Return how many chevrons the symbol of *tag* draws on the one page of *found*.

    A chevron is a shape that the symbol draws with its plugs and not without them.
    """
    (page,) = found.pages
    glyphs = page.placed.grid.glyphs
    (index,) = [i for i, g in enumerate(glyphs) if g.device == tag and g.cable is None]
    glyph = page.placed.grid.glyphs[index]
    bare = symbol(replace(glyph, plugs=()), style, page.placed.upright)
    shapes = page.placed.glyphs[index].shapes
    added = len(shapes) - len(bare.shapes)
    assert all(isinstance(s, Polyline) for s in shapes[len(bare.shapes) :])
    return added


def test_a_pin_has_a_chevron_for_each_molded_plug_that_its_lead_meets(tmp_path: Path) -> None:
    """A lead through cordsets draws chevrons at the device's pin, and no core (decisions #235).

    Sam ruled on 2026-12-18 that the molded connector leaves no doubt
    which lead is which. So a cordset, an extension and a receptacle draw
    no capsule. Each lead prints its connector pin and its colour, such as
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
    notes = {g.device: g.note for g in found.glyphs if g.note}
    assert notes == {"PX1": "WH spare", "PX2": "WH spare"}
    for preset in ("us", "iec"):
        style = PRESETS[preset]
        drawn_pages = package(built, style)
        assert page_checks.package_faults(built, drawn_pages, style) == []
        # A chevron at each of the three pins of PX1, and two at each pin of PX2.
        assert (chevrons(drawn_pages, "PX1", style), chevrons(drawn_pages, "PX2", style)) == (3, 6)
        assert (chevrons(drawn_pages, "LS1", style), chevrons(drawn_pages, "PLC1", style)) == (0, 0)
        texts = printed(drawn_pages)
        assert {"1 BN", "4 BK", "3 BU", "WH spare"} <= set(texts)


def test_a_ziplink_cable_draws_each_of_its_pins_joined(tmp_path: Path) -> None:
    """A ZIPLink cable draws as a field cable does, with every pin joined (decisions #235).

    A card's pin in a ZIPLink cable draws the cable's core, and then the
    module's terminal that the wire lands on, with no chevron. Sam ruled on
    2026-12-18 that a ZIPLink cable is plugged in at both ends. So each pin
    of the cable that carries no wire stands on a track of its own, under
    the capsule, joined to its module terminal and to the card's pin, with
    no "NC" stub. The card's pins join the box of the card above them.
    """
    built = build_text(tmp_path, PLUGS, "panel.py")[1]
    found = sheet_grid(built)
    (capsule,) = [g for g in found.glyphs if g.cable == "ZL_C0_CBL20"]
    pins = tuple(f"P1-{n}" for n in range(2, 21))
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
    assert terminals == [(track, capsule.column - 2) for track in range(1, 20)]
    (card,) = [g for g in found.glyphs if g.device == "PLC1"]
    # P1-11 leads to the module's terminal 16, and the card leaves it free.
    assert [w for w, _ in card.pins] == [
        "X1", "X2", "X3", "X4", "C2", "X5", "X6", "X7", "X8", None,
        "V1", "Y1", "Y2", "Y3", "Y4", "V2", "Y5", "Y6", "C0",
    ]  # fmt: skip
    assert (card.track, card.column) == (1, capsule.column + 2)
    # A free pin's line is a tie of mounting, and no wire runs on it. It is on the point
    # of the card's pin, or of the module's terminal where the card leaves the pin free.
    on = {pin: point.id for point in built.points for pin in point.pins}
    for track in range(4, 20):
        stop = capsule.column if track == 10 else capsule.column + 2
        port = found.cells[track, capsule.column].w
        assert port is not None and port.pin is not None, track
        point = on[port.pin]
        assert point is not None, track
        links = [found.cells[track, c].east for c in range(capsule.column - 2, stop)]
        assert links == [Link(point)] * len(links), track
