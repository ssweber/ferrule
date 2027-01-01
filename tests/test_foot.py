"""The return rail of a page with a foot rail stands at one place, and each block has one.

`Style.foot` is the depth of the band between the rail and the end of the
room for the rows. The iec preset sets it. The tests of the rule read the
placed pages of the composed drawings. The tests after them draw one case
each, such as two returns in one block or a circuit too long for the page.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from pathlib import Path

import page_checks
import pytest
import test_shapes as shapes
from crossed import cross
from return_shapes import RETURNS, drawing
from test_cut import cut_clean
from test_label_room import COMPOSED
from ways import WAYS, reading, sized

import ferrule
from ferrule import fonts
from ferrule.built import BuiltProject
from ferrule.figures import width
from ferrule.frame import Frame
from ferrule.grid.cells import NAME_KINDS, Glyph, Grid
from ferrule.grid.layers import AtComment, AtList, AtSlot, Entry, OnGlyph, layers
from ferrule.grid.nets import check
from ferrule.grid.page import Package, package
from ferrule.grid.place import place, trial
from ferrule.grid.placed import Placed
from ferrule.grid.sheet import Fitter, composed
from ferrule.scene import Box
from ferrule.style import PRESETS, Style

STYLE = PRESETS["iec"]
FEET = {
    "upright": STYLE,
    "level": replace(PRESETS["us"], foot=12, border="zones", contact_images="off"),
}
"""A style with a foot rail in each direction. No module asks which way the pages of such a style run.

A contact list that is longer than the band moves the rail back, and most lists
of a level page are longer than this one. So the level style draws no list.
`tests/test_contact_list.py` tests the rail beside a long list.
"""

EXAMPLES = Path(__file__).parent.parent / "examples"

CASES = [*COMPOSED, *(pytest.param(text, id=f"return: {n}") for n, text in RETURNS.items())]


def build(text: str) -> BuiltProject:
    return ferrule.build(shapes._record(text))


@pytest.fixture(scope="module", params=["tumbler", "pump"])
def example(request: pytest.FixtureRequest) -> BuiltProject:
    return ferrule.build(ferrule.record(EXAMPLES / request.param / f"{request.param}.py"))


def foot(style: Style, last: float | None = None) -> float:
    """Return where the return rail of a page of *style* stands, along the lines, when the room ends at *last*."""
    assert style.foot is not None
    if last is None:
        _, last, _, _ = style.circuits.spans(Frame(style).rows)
    return (int(last / style.grid + 1e-9) - style.foot) * style.grid


def rail(page: Placed) -> float:
    """Return where the return rail of *page* stands, or would stand on a page that draws none."""
    band = page.columns[page.grid.rail]
    return band.start + max(band.before, page.style.lane / 2)


def right(found: Grid) -> list[tuple[int, Glyph]]:
    """Return each name that stands right of the loads of *found*, with its index: the rails and the returns."""
    return [
        (i, g) for i, g in enumerate(found.glyphs) if g.column > found.end and g.kind in NAME_KINDS
    ]


def past_rail(page: Placed, index: int) -> bool:
    """Say whether glyph *index* of *page* is the name of an output of a load, such as X1 of a transformer."""
    glyph = page.grid.glyphs[index]
    return glyph.column > page.grid.rail and glyph.kind in ("arrow", "point")


def along(style: Style, size: tuple[float, float]) -> float:
    return style.circuits.along(*size)


# Two drawings of issue 283 place the return rail of page 2.1 one grid step or more short of
# the foot on a level page. Main draws them the same way, so the fault is older than this fix.
# Issue #293 tracks it.
SHORT_OF_THE_FOOT = {
    RETURNS[name]
    for name in (
        "an odd return to the rail of the bank of ret= among many blocks, issue 283",
        "two terminals of an odd return to the rail of the bank of ret=, issue 283",
    )
}


@pytest.mark.parametrize(("text", "style"), cross(CASES, FEET))
def test_the_return_rail_of_each_page_stands_at_the_foot(
    text: str, style: Style, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    """A page whose circuits reach past the foot keeps its own length.

    The rail of a page that draws none has no width, and the loads of the
    page stand where they would before a rail. `package()` places a page
    with room for its widest references, and for figures that a later
    pass may leave out. So the test finds the length of the page's own
    circuits with the entries and the room that `package()` placed it with.
    """
    if text in SHORT_OF_THE_FOOT and style is FEET["level"]:
        request.applymarker(
            pytest.mark.xfail(strict=True, reason="issue #293: the rail stands short of the foot")
        )
    used: dict[str, tuple[tuple[Entry, ...], Box]] = {}
    placed = Fitter.placed

    def noted(self: Fitter, page: Grid) -> Placed:
        found = placed(self, page)
        used[page.label] = found.entries, self.rows(page)
        return found

    monkeypatch.setattr(Fitter, "placed", noted)
    built = build(text)
    for page in package(built, style).pages:
        found = page.placed
        if not any(g.column == found.grid.end and not g.across for g in found.grid.glyphs):
            continue
        entries, room = used[found.grid.label]
        own = place(found.grid, entries, replace(style, foot=1000))
        _, last, _, _ = style.circuits.spans(room)
        _, end, _, _ = style.circuits.spans(Frame(style).room(width(page.figures, style)))
        assert last <= end + 1e-6, page.label
        assert rail(found) == pytest.approx(max(foot(style, last), rail(own))), page.label


@pytest.mark.parametrize(("text", "style"), cross(CASES, FEET))
def test_a_page_that_just_fits_with_no_foot_rail_fits_with_one(text: str, style: Style) -> None:
    """The room ends where each page of the drawing ends in the style with no foot rail, on the same grid."""
    built = build(text)
    loose = replace(style, foot=None)
    edge = style.margin + style.zone_band
    for page in package(built, style).pages:
        found = page.placed
        long = along(style, trial(found.grid, found.entries, loose).size)
        rows = Frame(style).rows
        first, _, above, below = style.circuits.spans(rows)
        x, y = style.circuits.xy(first, above)
        w, h = style.circuits.xy(long - edge - first, below - above)
        tight = Box(x, y, w, h)
        with_foot = trial(found.grid, found.entries, style, tight).size
        assert along(style, with_foot) <= long + 1e-6, page.label


@pytest.mark.parametrize("text", CASES)
def test_a_drawing_has_the_pages_and_the_findings_that_it_has_with_no_foot_rail(
    text: str,
) -> None:
    built = build(text)
    with_foot, without = package(built, STYLE), package(built, replace(STYLE, foot=None))
    assert [p.label for p in with_foot.pages] == [p.label for p in without.pages]
    assert with_foot.findings == without.findings


@pytest.mark.parametrize(("text", "style"), cross(CASES, FEET))
def test_each_block_has_one_rail_for_a_return(text: str, style: Style) -> None:
    """Each name right of the loads has a line, and no block prints the name of one return twice in reach of one rail."""
    built = build(text)
    for sheet in built.sheets:
        if not sheet.blocks:
            continue
        cut_clean(built, sheet, style)
        found = composed(built, sheet, style)
        blocks = [r for r in found.ranges if r.depth == 0]
        names: Counter[tuple[int, object, str]] = Counter()
        for _, glyph in right(found):
            cell = found.cells[glyph.track, glyph.column]
            assert cell.sides, f"the name {glyph.text} has no line"
            if glyph.kind == "return":
                assert cell.w is not None
                block = next(r.track for r in blocks if r.track <= glyph.track < r.stop)
                names[block, cell.w.point, glyph.text] += 1
        assert [key for key, n in names.items() if n > 1] == []


def test_the_loads_of_every_page_stand_in_line_and_the_band_holds_only_names_lists_and_comments(
    example: BuiltProject,
) -> None:
    """The loads of all pages stand in one line, and those with a terminal before the rail in another.

    Sheet 9 of Tumbler has the longest circuit. It reaches past the foot, so its page keeps its own
    length.
    """
    loads: dict[bool, set[float]] = {}
    long = {"9"} if example.project == "Tumbler" else set()
    for page in package(example, STYLE).pages:
        found = page.placed
        ends = [i for i, g in enumerate(found.grid.glyphs) if g.column == found.grid.end]
        if not ends:
            continue
        if page.label in long:
            assert rail(found) > foot(STYLE)
        else:
            assert rail(found) == pytest.approx(foot(STYLE))
            # A return that lands on a terminal has the terminal between the load and the rail.
            between = any(found.grid.end < g.column < found.grid.rail for g in found.grid.glyphs)
            end = round(found.columns[found.grid.end].end, 6)
            loads.setdefault(between, set()).add(end)
        for glyph, sym in zip(found.grid.glyphs, found.glyphs, strict=True):
            if glyph.kind not in NAME_KINDS:
                assert sym.box.y + sym.box.h < rail(found)
        lowest = max(
            (
                b.y + b.h
                for put in found.puts
                for at in [found.entries[put.entry].at]
                if not isinstance(at, AtList | AtComment)
                # The name of an output of a load stands past the rail, with its references.
                and not (isinstance(at, OnGlyph) and past_rail(found, at.glyph))
                for t in put.texts
                for b in [fonts.box(t, STYLE)]
            ),
            default=0.0,
        )
        assert lowest < rail(found) + 4 * STYLE.grid
    assert loads and all(len(places) == 1 for places in loads.values())


# ── The returns of one block ──────────────────────────────────────────


def one(rows: str, style: Style = STYLE) -> Grid:
    """Return the grid of the sheet that holds *rows*, after a check against the build."""
    built = build(drawing(rows))
    (sheet,) = built.sheets
    found = composed(built, sheet, style)
    assert check(found, built, sheet) == []
    return found


def row(n: int) -> str:
    return f"        with wire(LS{n}.no): load(R{n})\n"


def returning(rows: dict[int, str]) -> str:
    """Return a drawing of one block with a coil for each key, whose Return pin is pinned to the rail of its value."""
    text = drawing("    with power(P):\n" + "".join(row(n) for n in rows))
    for n, name in rows.items():
        text = text.replace(
            f'R{n} = ControlRelay("R{n}").spare("contact")',
            f'R{n} = ControlRelay("R{n}").spare("contact").pin(Return, {name})',
        )
    return text


def names(rows: dict[int, str], style: Style = STYLE) -> list[tuple[str, int]]:
    """Return the name and the column of each return of the block of `returning(rows)`, from its right rail on."""
    built = build(returning(rows))
    (sheet,) = built.sheets
    found = composed(built, sheet, style)
    assert check(found, built, sheet) == []
    cut_clean(built, sheet, style)
    return [(g.text, g.column - found.rail) for _, g in right(found)]


def test_the_loads_of_a_block_with_no_ret_share_one_rail_and_one_name() -> None:
    rows = {1: "N1", 2: "N1", 3: "N1"}
    assert names(rows) == [("N1", 0)]
    assert len(names(rows, WAYS["iec-level"])) == 3


def test_two_returns_side_by_side_stand_at_one_height() -> None:
    assert names({1: "N1", 2: "N1", 3: "N2", 4: "N2"}) == [("N1", 0), ("N2", 0)]


def test_two_returns_whose_loads_alternate_have_a_rail_each() -> None:
    assert names({1: "N1", 2: "N2", 3: "N1", 4: "N2"}) == [("N1", 0), ("N2", 1)]


def test_a_lone_return_under_the_rail_of_another_ends_at_its_name_past_the_rail() -> None:
    assert names({1: "N1", 2: "N2", 3: "N1"}) == [("N1", 0), ("N2", 1)]


def test_two_blocks_with_one_return_have_a_rail_each() -> None:
    found = one(
        "    with power(P, ret=N1):\n" + row(1) + row(2) + "    with power(Q, ret=N1):\n" + row(3)
    )
    assert [g.text for _, g in right(found)] == ["N1", "N1"]


def test_a_circuit_too_long_for_the_foot_stands_its_rail_further_on_one_page() -> None:
    long = ", ".join(f"LS{n}.no" for n in range(1, 9))
    pages = package(
        build(drawing(f"    with power(P, ret=N1):\n        with wire({long}): load(R1)\n")), STYLE
    ).pages
    (page,) = pages
    assert rail(page.placed) > foot(STYLE)


# ── What the foot rail does not settle ────────────────────────────────


@pytest.fixture(scope="module")
def tumbler() -> Package:
    return package(ferrule.build(ferrule.record(EXAMPLES / "tumbler" / "tumbler.py")), STYLE)


def part(page: Placed, kind: str, text: str) -> int:
    (index,) = [i for i, g in enumerate(page.grid.glyphs) if (g.kind, g.text) == (kind, text)]
    return index


def names_of_leads(page: Placed, tag: str) -> dict[int, str]:
    """Return the name at each lead of the secondary of transformer *tag*, by its line."""
    at = part(page, "end", tag)
    leads = {pin.line for pin in page.glyphs[at].pins if pin.name == "out"}
    named = {
        e.at.line: e.text
        for e in page.entries
        if isinstance(e.at, AtSlot) and (e.at.glyph, e.at.name, e.at.pin) == (at, "pin", "out")
    }
    assert leads and named.keys() == leads
    return named


def test_the_secondary_of_a_transformer_names_each_of_its_leads(tumbler: Package) -> None:
    names_of_leads(tumbler.page("2").placed, "T1")


@pytest.mark.xfail(
    strict=True,
    reason=(
        "issue #201: a block that starts at a pin stands in the column of the parts, past the top"
        " rail. R3 is in the box of a location too, and that box would then reach over the rail"
    ),
)
def test_the_box_that_a_block_starts_from_stands_at_the_top_rail(tumbler: Package) -> None:
    page = tumbler.page("9").placed
    top = page.middle(0, page.grid.glyphs[part(page, "arrow", "CALL_HEAT")].column)[1]
    assert page.glyphs[part(page, "source", "R3")].box.y == pytest.approx(top)


SECONDARY = """
from ferrule import *
from ferrule.hardware.generic import *
L1, L2 = Rail.supply("L1", "L2", volts="480vac")
with Location("Panel"):
    T1 = Transformer("T1", primary="480vac", secondary="120vac")
    PL1 = PilotLight("PL1")
A, B = T1.x1("120v-A"), T1.x2("120v-B")
with Sheet("S"):
    with power(L1, L2): load(T1)
    with power(A, ret=B): load(PL1)
"""


@pytest.mark.parametrize("name", FEET)
def test_the_names_of_a_secondary_are_the_outputs_of_the_type(name: str) -> None:
    built = build(SECONDARY)
    found = package(built, FEET[name])
    (page,) = found.pages
    assert names_of_leads(page.placed, "T1") == {0: "X1", 1: "X2"}
    assert page_checks.package_faults(built, found, FEET[name]) == []


def sensed(switches: int, screws: int) -> str:
    """Return a row of the input X1, through some limit switches and some terminals."""
    parts = [f"LS{10 + n}.no" for n in range(switches)] + [f"TB[{n + 1}]" for n in range(screws)]
    return f"    with power(P):\n        with wire({', '.join(parts)}): sense(PLC1.x[1])\n"


def driven(breakers: int, *terminals: str) -> str:
    """Return a row of a motor, through some breakers and then *terminals*."""
    parts = ", ".join([*(f"CB{n + 1}" for n in range(breakers)), *terminals])
    return f"    with power(L1, L2, L3):\n        with wire({parts}): load(MTR1)\n"


# Circuits that end in the last 14.4 points of the page, with no line that returns to a rail, and
# whether the pin names are turned. A turned name takes its width along the line, which is more
# than its height. So fewer parts fill the page.
NEAR = {
    "an input": (sensed(8, 3), True),
    "a motor": (driven(9), True),
    "an input, level names": (sensed(7, 5), False),
    "a motor, level names": (driven(8, "TB[1, 2, 3]", "TB[4, 5, 6]"), False),
}


@pytest.mark.parametrize(("rows", "along"), NEAR.values(), ids=NEAR)
def test_a_circuit_that_just_fits_the_page_stays_on_it(rows: str, along: bool) -> None:
    plc = '    PLC1 = C0_10DD2E_D("PLC1", "PLC").spare()\n' if "PLC1" in rows else ""
    text = drawing(rows).replace("    TB = ", f"{plc}    TB = ")
    built = build("from ferrule.hardware.automationdirect import *\n" + text)
    found = package(built, reading(STYLE, pin=along))
    assert [f.concise() for f in found.findings] == []
    page = found.pages[0]
    _, last, _, _ = STYLE.circuits.spans(Frame(STYLE).rows)
    assert last - page.placed.columns[-1].end < STYLE.lane
    assert page.placed.columns[page.placed.grid.rail].start == page.placed.columns[-1].end


def test_a_further_rail_of_a_block_takes_a_lane_of_its_own() -> None:
    """Only the further rails of a block make a page longer than it is with no foot rail."""
    built = build(returning({1: "N1", 2: "N2", 3: "N1", 4: "N2"}))
    sizes = [
        trial(found, layers(found, built, style), style).size
        for style in (replace(STYLE, foot=1000), sized(replace(STYLE, foot=None), height=100))
        for found in [composed(built, built.sheets[0], style)]
    ]
    assert along(STYLE, sizes[0]) - along(STYLE, sizes[1]) == pytest.approx(STYLE.lane)


def test_the_columns_past_the_rail_stay_in_the_room_of_a_shallow_band() -> None:
    style = replace(STYLE, foot=1)
    (page,) = package(build(returning({n: f"N{n % 2 + 1}" for n in range(1, 5)})), style).pages
    _, last, _, _ = style.circuits.spans(Frame(style).rows)
    assert page.placed.columns[-1].end <= last
    assert rail(page.placed) < foot(style)


# ── The room of a page ─────────────────────


def test_the_rail_counts_from_the_end_of_the_room_of_the_page() -> None:
    """On a level page the figures take room from the band, so the rail moves with them."""
    style = FEET["level"]
    built = build(drawing("    with power(P, ret=N1):\n" + row(1)))
    grid = composed(built, built.sheets[0], style)
    entries = layers(grid, built, style)
    whole, narrow = Frame(style).room(), Frame(style).room(144)
    assert narrow.w == whole.w - 144
    wide, less = place(grid, entries, style), place(grid, entries, style, narrow)
    assert wide == place(grid, entries, style, whole)
    assert rail(wide) - rail(less) == pytest.approx(144)
    assert rail(less) == pytest.approx(foot(style, narrow.x + narrow.w))
