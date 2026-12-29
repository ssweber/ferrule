"""Tests for the mark of a mechanical interlock between two contactors (`ferrule.grid.links`)."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest
import test_interlock as own
import test_shapes as shapes
from joined_rows import (
    APART,
    INTERLOCKED,
    INTERLOCKS,
    JOIN,
    ONE_DESCRIBED,
    PARTED,
    drawing,
    interlocked,
)
from test_pdf import read
from ways import WAYS

import ferrule
from ferrule import fonts, symbols
from ferrule.built import BuiltProject
from ferrule.findings import Finding
from ferrule.flow import UPRIGHT
from ferrule.grid.cells import Glyph
from ferrule.grid.layers import AtCell, AtSlot
from ferrule.grid.page import Page, draw, package
from ferrule.grid.placed import Placed, Put, wires
from ferrule.pdf import pdf
from ferrule.scene import Circle, Group, Item, Line, Polygon, Shape, struck
from ferrule.strokes import num
from ferrule.style import Style
from ferrule.svg import svg

# Two contactors whose rows join, with an interlock on both. A second sheet draws the coils.
PANEL = """\
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
PE = Rail.earth("PE")
with Location("Main"):
    MF = Contactor("M1", "Conveyor forward", aux="NC")
    MR = Contactor("M2", "Conveyor reverse", aux="NC")
    MI1 = MechInterlock("MI1").mount(MF, MR)
    SS1 = Selector("SS1", positions="FORWARD OFF REVERSE", contacts="FORWARD REVERSE")
with Location("Field"):
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("Power"):
    with power(L1, L2, L3), wire(MF): load(MTR1)
    with power(L3, L2, L1), wire(MR): load(MTR1)
with Sheet("Control"):
    with power(P, ret=N):
        with wire(SS1.forward, MR.aux.nc): load(MF)
        with wire(SS1.reverse, MF.aux.nc): load(MR)
"""

# The same rows, with types that a user writes for the contactors and for the interlock.
OWN_TYPES = own.TYPES + (
    "class ShopContactor(SideContactor):\n"
    "    contactor = True\n"
    "class ShopLock(HelperInterlock):\n"
    "    mech_interlock = True\n"
    'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")\n'
    'PE = Rail.earth("PE")\n'
    "with MAIN:\n"
    '    MI1 = ShopLock("MI1")\n'
    '    C1 = ShopContactor("C1").mount(MI1).spare("coil", "aux")\n'
    '    C2 = ShopContactor("C2").mount(MI1).spare("coil", "aux")\n'
    "with FIELD:\n"
    '    MTR1 = Motor("MTR1").pin(Earth, PE)\n'
    'with Sheet("S"):\n'
    "    with power(L1, L2, L3), wire(C1): load(MTR1)\n"
    "    with power(L3, L2, L1), wire(C2): load(MTR1)\n"
)


def pages(text: str, way: str) -> tuple[BuiltProject, tuple[Page, ...]]:
    built = ferrule.build(shapes._record(text))
    assert [f.concise() for f in built.errors] == []
    return built, package(built, WAYS[way]).pages


def marks(placed: Placed) -> list[Put]:
    """Return what *placed* draws for each interlock."""
    return [put for put in placed.puts if placed.entries[put.entry].layer == "links"]


def the_mark(found: tuple[Page, ...]) -> tuple[Placed, Put]:
    """Return the one mark on *found*, with its page."""
    (each,) = ((page.placed, put) for page in found for put in marks(page.placed))
    return each


def ends(placed: Placed, put: Put) -> tuple[Glyph, symbols.Symbol, Glyph, symbols.Symbol]:
    """Return the two symbols that the link of *put* runs between, the one nearer the first track first."""
    entry, found = placed.entries[put.entry], []
    for at in (entry.at, entry.to):
        assert isinstance(at, AtCell)
        index = placed.grid.cells[at.track, at.column].glyph
        assert index is not None
        found += [placed.grid.glyphs[index], placed.glyphs[index]]
    one, first, two, last = found
    assert one.track < two.track
    return one, first, two, last


def tips(line: Line) -> tuple[tuple[float, float], tuple[float, float]]:
    return (line.x1, line.y1), (line.x2, line.y2)


def drawn(put: Put) -> list[Line]:
    return [shape for shape in put.shapes if isinstance(shape, Line)]


def pole_link(sym: symbols.Symbol) -> list[Shape]:
    """Return the dashed link of *sym* when it runs through all the poles, or all the shapes of *sym*."""
    links = [s for s in sym.shapes if isinstance(s, Line) and s.role == "link"]
    outer = [{(pin.x, pin.y)[axis] for pin in sym.pins} for axis in (0, 1)]
    if len(links) == 1 and any(
        min(ends) < min(lines) and max(lines) < max(ends)
        for ends, lines in zip(zip(*tips(links[0]), strict=True), outer, strict=True)
    ):
        return [*links]
    return [*sym.shapes]


def left_open(placed: Placed, put: Put) -> list[tuple[float, float]]:
    """Return the parts of the way between the two pole links where neither *put* nor a text stands.

    The way starts and ends one gap of the dashes from the links. Each part
    is a (start, stop) of more than one dash, because a shorter piece is not drawn.
    """
    style, flow, lines = placed.style, placed.flow, drawn(put)
    dash = style.pens.link.dash or 0.0
    _, first, _, last = ends(placed, put)
    (a0, a1, _, top), (b0, b1, bottom, _) = (
        flow.spans(symbols.ink(pole_link(sym), style)) for sym in (first, last)
    )
    a, b, start, stop = (a0 + a1) / 2, (b0 + b1) / 2, top + dash, bottom - dash
    texts = [fonts.clear(text, style) for other in placed.puts for text in other.texts]
    held = [
        flow.spans(box) for box in (*texts, *(symbols.ink([shape], style) for shape in put.shapes))
    ]
    turned = [(c0, c1, a0, a1) for a0, a1, c0, c1 in held]
    if a == pytest.approx(b):
        ways = [(a, start, stop, held)]
    else:
        (step,) = {
            flow.across(*p)
            for p, q in map(tips, lines)
            if flow.along(*p) != pytest.approx(flow.along(*q))
        }
        ways = [(a, start, step, held), (step, min(a, b), max(a, b), turned), (b, step, stop, held)]
    found = []
    for place, low, high, boxes in ways:
        for _, _, c0, c1 in sorted((s for s in boxes if s[0] <= place <= s[1]), key=lambda s: s[2]):
            if min(c0, high) - low > dash + 0.01:
                found.append((low, min(c0, high)))
            low = max(low, c1)
        if high - low > dash + 0.01:
            found.append((low, high))
    return found


def bare(page: str) -> str:
    """Return the SVG *page* without its links."""
    return re.sub(r'\s*<g class="layer links".*?</g>', "", page, flags=re.DOTALL)


def check_mark(placed: Placed, put: Put) -> None:
    """Assert that the mark *put* runs between its two symbols, and stands on nothing on its way."""
    style, flow, lines = placed.style, placed.flow, drawn(put)
    (triangle,) = (shape for shape in put.shapes if isinstance(shape, Polygon))
    assert lines and len(put.shapes) == len(lines) + 1
    assert {line.role for line in lines} == {"link"}

    # The triangle is open. Its point is down on every page, and its size comes from the style.
    left, right, point = triangle.points
    half = style.sizes.interlock_half
    assert not triangle.fill and left[1] == right[1] < point[1]
    assert (point[0] - left[0], right[0] - point[0]) == pytest.approx((half, half))

    for text in (text for other in placed.puts for text in other.texts):
        assert not struck(put.shapes, fonts.clear(text, style)), text.text

    # The triangle touches no wire and no symbol. Its middle is on the line.
    mark = symbols.ink([triangle], style)
    assert [at for box, _, at in wires(placed) if mark.meets(box)] == []
    assert [sym for sym in placed.glyphs if mark.meets(sym.box)] == []
    x, y = point[0], (left[1] + point[1]) / 2
    assert any(line.x1 == line.x2 == x or line.y1 == line.y2 == y for line in lines)

    # The line starts past the one symbol, ends before the other, and runs through no symbol.
    _, first, _, last = ends(placed, put)
    _, _, start, stop = flow.spans(symbols.ink(lines, style))
    assert flow.spans(first.box)[3] - 0.01 <= start and stop <= flow.spans(last.box)[2] + 0.01
    assert [sym for sym in placed.glyphs if struck(lines, sym.box)] == []

    # A text is all that interrupts the line, from the one pole link to the other.
    assert left_open(placed, put) == []

    # Where the link meets a wire, the two cross square. So the link lies along no wire.
    for line in lines:
        level = line.y1 == line.y2
        assert level or line.x1 == line.x2
        for box, _, _ in wires(placed):
            if symbols.ink([line], style).meets(box):
                assert level != (box.h == 0)


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", INTERLOCKED)
def test_a_line_with_a_triangle_runs_between_the_two_contactors(name: str, way: str) -> None:
    rows, pair, says = INTERLOCKS[name]
    built, found = pages(INTERLOCKED[name], way)
    placed, put = the_mark(found)
    one, _, two, _ = ends(placed, put)
    assert {one.device, two.device} == set(pair)
    check_mark(placed, put)

    # Without the mounting there is no mark, and the rest of the page is the same.
    plain, others = pages(interlocked(drawing(rows), *pair, says, mounted=False), way)
    assert [put for page in others for put in marks(page.placed)] == []
    for page, other in zip(found, others, strict=True):
        more = longer(page.placed, other.placed)
        if not more:
            assert bare(svg(draw(built, page))) == svg(draw(plain, other))
        else:
            # On an upright page, the description between the two can take more lines.
            assert placed.flow == UPRIGHT
            assert more == [(two.device, two.description)]


def longer(placed: Placed, plain: Placed) -> list[tuple[str | None, str]]:
    """Return the device and the words of each text that takes more lines on *placed* than on *plain*.

    The words of all texts are the same on both.
    """
    ones, twos = ([put for put in each.puts if put.texts] for each in (placed, plain))
    found = []
    for one, two in zip(ones, twos, strict=True):
        words, others = (" ".join(text.text for text in put.texts) for put in (one, two))
        assert words == others
        if len(one.texts) != len(two.texts):
            assert len(one.texts) > len(two.texts)
            at = placed.entries[one.entry].at
            assert isinstance(at, AtSlot)
            found.append((placed.grid.glyphs[at.glyph].device, words))
    return found


@pytest.mark.parametrize("name", ONE_DESCRIBED)
def test_a_description_of_the_second_contactor_alone_leaves_room_for_the_mark(name: str) -> None:
    # On an IEC page, a wider text would fill the gap between the two contactors.
    built, found = pages(INTERLOCKED[name], "iec")
    check_mark(*the_mark(found))
    assert package(built, WAYS["iec"]).findings == ()


@pytest.mark.parametrize("way", WAYS)
def test_the_line_crosses_wires_with_no_dot(way: str) -> None:
    text = INTERLOCKED["an interlock whose line crosses the wires of an And in an Or"]
    built, found = pages(text, way)
    placed, put = the_mark(found)
    style = placed.style
    crossed = [
        box
        for box, _, _ in wires(placed)
        if any(symbols.ink([line], style).meets(box) for line in drawn(put))
    ]
    assert len(crossed) >= 3
    (page,) = (page for page in found if page.placed is placed)
    dots = [
        shape for shape in flat(draw(built, page).items) if isinstance(shape, Circle) and shape.fill
    ]
    assert dots
    for dot in dots:
        assert not struck(drawn(put), symbols.ink([dot], style))


def flat(items: tuple[Item, ...]) -> list[Item]:
    """Return *items* with the items of each group in its place."""
    return [
        each for item in items for each in (flat(item.items) if isinstance(item, Group) else [item])
    ]


@pytest.mark.parametrize("way", WAYS)
def test_the_line_goes_straight_on_from_link_to_link(way: str) -> None:
    placed, put = the_mark(pages(PANEL, way)[1])
    _, first, _, last = ends(placed, put)
    links = [
        s for sym in (first, last) for s in sym.shapes if isinstance(s, Line) and s.role == "link"
    ]
    # A US contactor has a link from each pole to the next.
    assert len(links) == (2 if way.startswith("iec") else 4)
    places = [placed.flow.along(*at) for line in (*links, *drawn(put)) for at in tips(line)]
    assert places == pytest.approx([places[0]] * len(places))


# The two contactors of `PANEL`, each with a sheet of its own.
SHEETS = PANEL.replace(
    "    with power(L3, L2, L1), wire(MR)",
    'with Sheet("Power 2"):\n    with power(L3, L2, L1), wire(MR)',
    1,
)


def check_not_shown(findings: tuple[Finding, ...], name: str, one: str, two: str) -> None:
    """Assert that *findings* say once that no page shows the interlock *name* of *one* and *two*."""
    (said,) = (f for f in findings if f.code == "interlock-not-drawn")
    assert said.level == "info"
    assert f"no page shows that {name} interlocks {one} and {two}" in said.message
    assert f"write the row of {one} and the row of {two} one after the other" in (said.hint or "")


# Two contactors in joined rows that get no mark.
UNMARKED = {
    "a row between them": ("three contactors, the second turned", ("M1", "M3")),
    "a contactor of an Or between them": ("a pair with an Or in the first row", ("M1", "M2")),
    "both in one Or": ("a pair with an Or in the first row", ("M1", "M3")),
    "both in series": ("a bypass around a soft starter", ("M1", "M3")),
}


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", UNMARKED)
def test_contactors_that_do_not_stand_next_to_each_other_have_no_mark(name: str, way: str) -> None:
    rows, pair = UNMARKED[name]
    built, found = pages(interlocked(drawing(JOIN[rows]), *pair), way)
    plain, others = pages(interlocked(drawing(JOIN[rows]), *pair, mounted=False), way)
    assert [held.hosts for held in built.interlocks] == [pair]
    for page, other in zip(found, others, strict=True):
        assert svg(draw(built, page)) == svg(draw(plain, other))
    findings = package(built, WAYS[way]).findings
    check_not_shown(findings, "MI1", *pair)
    assert [f.concise() for f in findings if f.code != "interlock-not-drawn"] == [
        f.concise() for f in package(plain, WAYS[way]).findings
    ]


@pytest.mark.parametrize("way", WAYS)
def test_the_line_between_two_columns_has_one_step(way: str) -> None:
    text = INTERLOCKED["an interlock on a bypass and the contactor after a soft starter"]
    placed, put = the_mark(pages(text, way)[1])
    flow, lines = placed.flow, drawn(put)
    steps = {flow.across(*a) for a, b in map(tips, lines) if flow.along(*a) != flow.along(*b)}
    places = {flow.along(*a) for a, b in map(tips, lines) if flow.along(*a) == flow.along(*b)}
    assert (len(steps), len(places)) == (1, 2)


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize(
    "name",
    [
        "a pair from two sources",
        "a pair with a row between them",
        "a pair with a name after a contactor",
        "a star-delta starter",
    ],
)
def test_contactors_whose_rows_stay_apart_have_no_mark(name: str, way: str) -> None:
    built, found = pages(interlocked(drawing(APART[name]), "M1", "M2"), way)
    assert [held.hosts for held in built.interlocks] == [("M1", "M2")]
    assert [put for page in found for put in marks(page.placed)] == []
    check_not_shown(package(built, WAYS[way]).findings, "MI1", "M1", "M2")


@pytest.mark.parametrize("way", WAYS)
def test_contactors_on_two_sheets_have_no_mark(way: str) -> None:
    built, found = pages(SHEETS, way)
    assert [put for page in found for put in marks(page.placed)] == []
    check_not_shown(package(built, WAYS[way]).findings, "MI1", "M1", "M2")


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", INTERLOCKED)
def test_a_mark_that_a_page_shows_gets_no_info(name: str, way: str) -> None:
    built, _ = pages(INTERLOCKED[name], way)
    codes = {f.code for f in package(built, WAYS[way]).findings}
    assert "interlock-not-drawn" not in codes


def test_each_interlock_gets_an_info_of_its_own() -> None:
    # MI1 is on M1 and M2, whose mark the page draws. The other two are on contactors that stand apart.
    more = "".join(
        f'    M{n} = Contactor("M{n}", "Slow", aux="NC")\n'
        f'    M{n + 1} = Contactor("M{n + 1}", "Fast", aux="NC")\n'
        f'    MI{n} = MechInterlock("MI{n}").mount(M{n}, M{n + 1})\n'
        f'    M{n}.spare("coil", "aux")\n    M{n + 1}.spare("coil", "aux")\n'
        for n in (3, 5)
    )
    text = PANEL.replace('with Location("Field"):\n', f'{more}with Location("Field"):\n', 1)
    text = text.replace(
        'with Sheet("Power"):\n',
        "".join(f'    MTR{n} = Motor("MTR{n}").pin(Earth, PE)\n' for n in range(3, 7))
        + 'with Sheet("Power"):\n',
        1,
    )
    text += 'with Sheet("Apart"):\n' + "".join(
        f"    with power(L1, L2, L3), wire(M{n}): load(MTR{n})\n" for n in range(3, 7)
    )
    built, found = pages(text, "us")
    assert len([put for page in found for put in marks(page.placed)]) == 1
    infos = [f for f in package(built, WAYS["us"]).findings if f.code == "interlock-not-drawn"]
    assert len(infos) == 2
    check_not_shown((infos[0],), "MI3", "M3", "M4")
    check_not_shown((infos[1],), "MI5", "M5", "M6")


def test_a_sheet_whose_rows_a_cut_parts_has_no_mark() -> None:
    text = drawing(PARTED["a pair with a header too long for a page"])
    built, found = pages(interlocked(text, "M1", "M2"), "iec")
    assert any(page.placed.grid.apart for page in found)
    assert [put for page in found for put in marks(page.placed)] == []
    check_not_shown(package(built, WAYS["iec"]).findings, "MI1", "M1", "M2")


@pytest.mark.parametrize("way", WAYS)
def test_the_sheet_of_the_coils_has_no_mark(way: str) -> None:
    built, found = pages(PANEL, way)
    text = "".join(line for line in PANEL.splitlines(True) if "MI1" not in line)
    plain, others = pages(text, way)
    assert [len(marks(page.placed)) for page in found if page.placed.grid.cells] == [1, 0]
    for page, other in zip(found, others, strict=True):
        assert bare(svg(draw(built, page))) == svg(draw(plain, other))


@pytest.mark.parametrize("way", WAYS)
def test_types_that_a_user_writes_get_the_mark(way: str) -> None:
    built, found = pages(OWN_TYPES, way)
    assert [held.hosts for held in built.interlocks] == [("C1", "C2")]
    placed, put = the_mark(found)
    one, _, two, _ = ends(placed, put)
    assert (one.device, two.device) == ("C1", "C2")
    check_mark(placed, put)


def check_left_out(built: BuiltProject, style: Style, hint: str) -> None:
    """Assert that the page draws no part of the mark of M1 and M2, and says so with *hint*."""
    found = package(built, style)
    assert the_mark(found.pages)[1].shapes == ()
    (said,) = (f for f in found.findings if "interlock" in f.message)
    assert "the mechanical interlock of M1 and M2 is not shown" in said.message
    assert said.hint == hint
    assert "interlock-not-drawn" not in {f.code for f in found.findings}


SHORTEN = "shorten the description of {}, or leave it out. The page draws either way"


# On a level page, the description of the upper contactor stands between the two. On an upright
# page, that of the second one does.
@pytest.mark.parametrize(
    ("way", "tag"), [("us", "M1"), ("iec-level", "M1"), ("iec", "M2"), ("us-upright", "M2")]
)
def test_a_triangle_with_no_room_leaves_the_line_out_too(way: str, tag: str) -> None:
    style = WAYS[way]
    large = replace(style, symbols=replace(style.symbols, interlock_half=9.0))
    check_left_out(pages(PANEL, way)[0], large, SHORTEN.format(tag))


@pytest.mark.parametrize("way", ["us", "iec-level"])
def test_a_line_with_no_room_leaves_the_triangle_out_too(way: str) -> None:
    style = WAYS[way]
    small = replace(style, types=replace(style.types, pin=replace(style.types["pin"], size=5)))
    check_left_out(pages(drawn_pair(), way)[0], small, SHORTEN.format("M1"))


def drawn_pair() -> str:
    return INTERLOCKED["an interlock on a pair that ends at terminals"]


# Another class for the interlock of `PANEL`, and whether the class makes it an interlock.
CLASSES = {
    "a cover with the same plugs": (
        "class Lock(Device):\n"
        '    left = Attach(kind="mech-interlock", plug=True)\n'
        '    right = Attach(kind="mech-interlock", plug=True)\n',
        False,
    ),
    "an interlock with a contact of its own": (
        'class Lock(MechInterlock):\n    one = Contact(nc=("01", "02"))\n',
        True,
    ),
    "an interlock with plugs of its own": (
        "class Lock(Device):\n"
        "    mech_interlock = True\n"
        '    left = Attach(kind="mech-interlock", plug=True)\n'
        '    right = Attach(kind="mech-interlock", plug=True)\n',
        True,
    ),
}


@pytest.mark.parametrize("name", CLASSES)
def test_the_class_says_that_a_device_is_an_interlock(name: str) -> None:
    lines, held = CLASSES[name]
    head = "from ferrule.device import Device\nfrom ferrule.parts import Attach, Contact\n"
    spare = '.spare("one")' if "one =" in lines else ""
    text = PANEL.replace("L1, L2, L3 =", f"{head}{lines}L1, L2, L3 =", 1).replace(
        'MechInterlock("MI1").mount(MF, MR)', f'Lock("MI1").mount(MF, MR){spare}'
    )
    built, found = pages(text, "us")
    assert [each.hosts for each in built.interlocks] == ([("M1", "M2")] if held else [])
    assert len([put for page in found for put in marks(page.placed)]) == held


def test_an_interlock_on_one_contactor_is_in_no_list() -> None:
    lines = (
        "from ferrule.device import Device\nfrom ferrule.parts import Attach\n"
        "class Lock(Device):\n    mech_interlock = True\n"
        '    left = Attach(kind="mech-interlock", plug=True)\n'
    )
    text = PANEL.replace("L1, L2, L3 =", f"{lines}L1, L2, L3 =", 1)
    built, _ = pages(
        text.replace('MechInterlock("MI1").mount(MF, MR)', 'Lock("MI1").mount(MF)'), "us"
    )
    assert built.interlocks == []


def test_the_svg_and_the_pdf_both_draw_the_mark() -> None:
    built, found = pages(PANEL, "us")
    (page,) = (page for page in found if marks(page.placed))
    scene = draw(built, page)
    _, put = the_mark(found)
    (triangle,) = (shape for shape in put.shapes if isinstance(shape, Polygon))
    points = [(num(x), num(y)) for x, y in triangle.points]
    written = svg(scene)
    assert f'<polygon class="detail" points="{" ".join(map(",".join, points))}"' in written
    stream = read(pdf([("2", scene)], "T", page.placed.style)).pages[0].get_contents()
    assert stream is not None
    drew = stream.get_data().decode("ascii", "replace")
    for start in (points[0], *((num(line.x1), num(line.y1)) for line in drawn(put))):
        assert f"{' '.join(start)} m" in drew
