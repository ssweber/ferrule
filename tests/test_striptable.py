"""The table of a terminal strip that a sheet's `show=` lists (`ferrule.striptable`).

`read()` reads each table back from the drawn shapes, as a person does: the
cells between the lines, the texts in each cell and the jumpers between the
dots. The tests compare what it reads with the terminal list.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from io import BytesIO
from pathlib import Path

import pytest
from oracle import _box, _flat, cites, line_y
from pypdf import PdfReader
from test_banks import loads
from test_build import build_all
from test_wirelist import past_cores
from ways import STYLES

from ferrule.built import BuiltProject
from ferrule.cli import main
from ferrule.fonts import box
from ferrule.frame import Frame, page_note
from ferrule.grid.page import Package, Page, draw, package
from ferrule.scene import Box, Circle, Group, Line, Rect, Scene, Text, struck
from ferrule.style import PAPERS, Style
from ferrule.terminallist import terminal_list

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"

PANEL = """\
from ferrule import *
from ferrule.hardware.generic import *

class TwoLevel(Terminals):
    part = "TWO"; maker = "Shop"; wires = 2; levels = 2
class Ground(Terminals):
    part = "GND"; maker = "Shop"; wires = 2; kind = "ground"

Project("Strips")
L, N = Rail.supply("L", neutral="N", volts="120vac")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
with Location("Panel"):
    P, M = Rail.supply("P", neutral="M", volts="24vdc")
    PE = Rail.earth("PE")
    X1 = Strip("X1", P=Bank(TwoLevel(4)), S=Terminals(TwoLevel(4), level=2))
    X2 = Strip("X2", A=Bank(3), J=Comb(), B=Bank(2, stop_after=True), T=Terminals(2), G=Terminals(Ground(["PE"])))
    X3 = Strip("X3")
    X4 = Strip("X4", T=Terminals({long}))
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").pin(Return, N).spare("contact")
with Location("Machine"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    H1 = Horn("H1")
    M1 = Motor("M1").pin(Earth, X2.PE)
{first}
with Sheet("Rows"{rows}):
    with power(P): feed(X1.P)
    with power(M): feed(X2.A)
    with power(PE): feed(X2.PE)
    with power(X1.P, ret=M):
        with wire(LS1.no("31"), X1["1.2"]): load(R1)
        with wire(LS2.no("32"), X1["2.2"]): load(R2)
        with wire(X4[1]): load(H1)
    with power(L):
        with wire(X4[2]): load(R3)
    with power(L1, L2, L3): load(M1)
{last}
"""

SHOWN = 'with Sheet("Strips", show=[X1, X2, X3, X4]): ...'

WAYS: dict[str, Style] = {
    f"{preset} {paper} {layout}": replace(style, sheet_size=size, sheet_layout=layout)
    for preset, style in STYLES.items()
    for paper, size in PAPERS.items()
    for layout in ("landscape", "portrait")
}


def panel(
    folder: Path, first: str = "", rows: str = "", last: str = SHOWN, long: int = 4
) -> BuiltProject:
    _, built = build_all(folder, PANEL.format(first=first, rows=rows, last=last, long=long))
    assert not built.errors, built.errors
    return built


@dataclass
class Read:
    """The table of one strip, read from every page that draws a part of it.

    `wires` holds the side, the number and the far end of each wire of a terminal, and `refs` its
    references in DRAWN AT. `drawn` holds the lines of DRAWN AT of each row. `joined` holds each
    two terminals that a line joins, and `combs` those whose line is left of the markings. A dot
    with no line joins the terminals of one marking, whose number is in `counts`. `levels`
    holds the level whose columns a terminal stands in.
    """

    pages: list[str] = field(default_factory=list)
    wires: dict[str, list[tuple[str, str, str]]] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    levels: dict[str, int] = field(default_factory=dict)
    refs: dict[str, list[str]] = field(default_factory=dict)
    drawn: list[list[str]] = field(default_factory=list)
    joined: set[frozenset[str]] = field(default_factory=set)
    combs: set[frozenset[str]] = field(default_factory=set)
    stops: list[int] = field(default_factory=list)
    earths: set[str] = field(default_factory=set)
    says: list[str] = field(default_factory=list)


def texts(group: Group) -> list[Text]:
    return [each for each in group.items if isinstance(each, Text)]


def held(row: tuple[Group, float, float], left: float, right: float) -> list[str]:
    """Return the texts of a row, as its table, its top and its height, between *left* and *right*."""
    group, top, tall = row
    return [
        t.text
        for t in texts(group)
        if left < box(t).x + box(t).w / 2 < right and top < t.y < top + tall
    ]


def read(found: Package, tag: str) -> Read:
    """Read the table of strip *tag* from the shapes on the pages of *found*."""
    table = Read()
    # Where the line of each jumper leaves the row before, by its column, and the terminal there.
    open_at: dict[tuple[int, bool], str] = {}
    for page in found.pages:
        for group in page.tables:
            if group.data != (("strip", tag),):
                continue
            table.pages.append(page.label)
            lines = [each for each in group.items if isinstance(each, Line)]
            rects = [each for each in group.items if isinstance(each, Rect)]
            unit = page.placed.style.grid
            stops = sorted({r.y for r in rects if r.h < unit})
            cells = [r for r in rects if r.h > unit]
            if not cells:
                table.says += [t.text for t in texts(group) if t.role == "note"]
                continue
            grid = [each for each in lines if each.role == "grid"]
            xs = sorted({round(each.x1, 3) for each in grid if each.x1 == each.x2})
            blocks = sorted({(r.y, r.h) for r in cells})
            table.stops += [len(table.drawn) + sum(top < y for top, _ in blocks) for y in stops]
            for top, tall in blocks:
                here = sorted({round(r.x, 3) for r in cells if r.y == top})
                sides = sorted({*xs, *here, round(max(r.x + r.w for r in cells if r.y == top), 3)})
                middle = top + tall / 2

                row = (group, top, tall)
                drawn = held(row, xs[-2], xs[-1])
                levels = [(here[k], here[k + 1]) for k in range(0, len(here), 2)]
                for level, (mark_x, bar_x) in enumerate(levels):
                    at = sides.index(mark_x)
                    end = round(next(r.x + r.w for r in cells if round(r.x, 3) == bar_x), 3)
                    after = [x for x in xs if x > end]
                    inside = held(row, sides[at - 2], sides[at - 1])
                    numbers = held(row, sides[at - 1], mark_x)
                    (marking,) = held(row, mark_x, bar_x) or [""]
                    outs, outside = held(row, end, after[0]), held(row, after[0], after[1])
                    if not marking:
                        assert not (inside or numbers or outs or outside)
                        continue
                    if many := re.fullmatch(r"(.*) \(x(\d+)\)", marking):
                        marking, table.counts[many[1]] = many[1], int(many[2])
                    own = [ls for ls in drawn if len(levels) == 1 or f"LEVEL {level + 1} " in ls]
                    table.refs[marking] = re.findall(r"\([^)]*\)", " ".join(own))
                    if outside == ["spare"]:
                        outs = [""]
                    wires = [("in", *pair) for pair in zip(numbers, inside, strict=True)]
                    wires += [("out", *pair) for pair in zip(outs, outside, strict=True)]
                    assert marking not in table.wires, f"{marking} is there twice"
                    table.wires[marking] = wires
                    table.levels[marking] = level + 1
                    for comb, x0, x1 in ((False, bar_x, end), (True, mark_x - 1.2 * unit, mark_x)):
                        ink = [
                            each
                            for each in lines
                            if each.role == "line"
                            and x0 < each.x1 < x1
                            and top <= each.y1 < top + tall
                        ]
                        dots = [
                            each
                            for each in group.items
                            if isinstance(each, Circle) and x0 < each.cx < x1 and each.cy == middle
                        ]
                        up = any(each.y1 == top for each in ink)
                        down = any(each.y2 >= top + tall for each in ink)
                        if dots and not ink:
                            table.joined.add(frozenset((marking,)))
                        assert dots or not ink, "a line passes a terminal with no dot"
                        before = open_at.pop((level, comb), None)
                        assert (before is not None) == up
                        if before is not None:
                            table.joined.add(frozenset((before, marking)))
                            if comb:
                                table.combs.add(frozenset((before, marking)))
                        if down:
                            open_at[level, comb] = marking
                    if any(
                        each.role == "symbol" and each.y1 == each.y2 and bar_x < each.x1 < end
                        for each in lines
                        if top < each.y1 < top + tall
                    ):
                        table.earths.add(marking)
                table.drawn.append(drawn)
    assert not open_at, "a jumper goes nowhere"
    return table


def listed(built: BuiltProject, tag: str) -> tuple[dict[str, list[tuple[str, str]]], set]:
    """Return the number and the far end of each wire on each terminal of *tag*, and the joined terminals, from the list."""
    wires: dict[str, list[tuple[str, str]]] = {}
    joined: set[frozenset[str]] = set()
    for strip, _, terminal, number, far, jumper in terminal_list(built):
        if strip != tag or not terminal:
            continue
        held = wires.setdefault(terminal, [])
        if number or far:
            held.append((number, far))
        for other in re.findall(r"[^ ,]+:([^ ,]+)", jumper):
            joined.add(frozenset((terminal, other)))
    return wires, joined


def assert_as_listed(built: BuiltProject, found: Package, tag: str) -> Read:
    table = read(found, tag)
    wires, joined = listed(built, tag)
    assert {mark: sorted(w[1:] for w in each) for mark, each in table.wires.items()} == {
        mark: sorted(each) for mark, each in wires.items()
    }
    assert table.joined == joined
    return table


def printed_on(group: Scene | Group) -> Iterator[Text]:
    for each in group.items:
        if isinstance(each, Text):
            yield each
        elif isinstance(each, Group):
            yield from printed_on(each)


def faults(built: BuiltProject, page: Page) -> list[str]:
    """Return each fault of the tables of *page*.

    A text leaves its room, or it touches a line or another text of the tables. Or a shape of the
    page that is not in a table, such as a figure or a row, reaches into a table.
    """
    style = page.placed.style
    frame = Frame(style)
    room = Box(frame.inner.x, frame.inner.y, frame.inner.w, frame.title.y - frame.inner.y)
    ink = [each for group in page.tables for each in group.items if not isinstance(each, Text)]
    boxes = [(t.text, box(t, style)) for group in page.tables for t in texts(group)]
    found = [f"{text} stands on a line" for text, each in boxes if struck(ink, each)]
    for text, each in boxes:
        if not (
            room.x < each.x
            and each.x + each.w < room.x + room.w
            and room.y < each.y
            and each.y + each.h < room.y + room.h
        ):
            found.append(f"{text} leaves the page")
    found += [
        f"{a} stands on {b}"
        for n, (a, one) in enumerate(boxes)
        for b, two in boxes[n + 1 :]
        if one.meets(two)
    ]
    tables = [Box(*around(group, style)) for group in page.tables]
    others = [
        i for i in draw(built, page).items if not isinstance(i, Group) or i not in page.tables
    ]
    found += [
        f"{shape} stands on a table"
        for shape in _flat(tuple(others))
        for each in tables
        if each.meets(Box(*_box(shape, style)))
    ]
    return found


def around(group: Group, style: Style) -> tuple[float, float, float, float]:
    """Return the box (x, y, w, h) around all shapes of *group*."""
    boxes = [_box(shape, style) for shape in _flat((group,))]
    x, y = min(b[0] for b in boxes), min(b[1] for b in boxes)
    return x, y, max(b[0] + b[2] for b in boxes) - x, max(b[1] + b[3] for b in boxes) - y


def codes(found: Package) -> list[str]:
    return [each.code for each in found.findings if each.level != "info"]


def test_the_tables_of_tumbler_have_what_the_pdf_prints(tmp_path: Path) -> None:
    text = TUMBLER.read_text("utf-8").replace(
        "show=[TB1, TB2, TB3]", "show=[TB1, TB2, TB3, TB4, TB5]"
    )
    assert "TB4, TB5]" in text
    _, built = build_all(tmp_path, text)
    found = package(built)
    # Sheet 8 prints the table of TB4: the numbers 15, 24, 25 and 26, with R5-8 - 11 at the
    # interior side of terminal 1 and LS3 - 1 at its exterior side.
    main = assert_as_listed(built, found, "TB4")
    assert main.wires["1"] == [("in", "15", "R5-8:11"), ("out", "15", "LS3:1")]
    numbers = {mark: {number for _, number, _ in wires} for mark, wires in main.wires.items()}
    assert numbers == {"1": {"15"}, "2": {"24"}, "3": {"25"}, "4": {"26"}}
    assert main.joined == set()
    # Sheet 7 prints the table of the strip in the HMI panel, TB1 there and TB5 here: 24vdc on 1,
    # a jumper from 2 to 3, and 16 on 4 with AS1 - A1 inside and R5-8 - 12 outside.
    panel_strip = assert_as_listed(built, found, "TB5")
    assert {number for _, number, _ in panel_strip.wires["1"]} == {"24vdc"}
    assert panel_strip.joined == {frozenset("23")}
    # The wire of 16 comes through a core of cbl2, which the table prints and the PDF does not.
    assert panel_strip.wires["4"] == [("in", "16", "AS1:A1"), ("out", "16", "cbl2:3")]
    wires = past_cores(built)
    assert ("16", "R5-8:12", "TB5:4") in wires
    # The PDF puts AS1's 0 V on terminal 2. In the box of the 480 V machine it is on 3, and the
    # cable and HMI1 are on 2. The box has two ground blocks that the PDF doesn't, so the strip
    # has six blocks between its end stops, and not four.
    assert panel_strip.wires["2"] == [("in", "0vdc", "HMI1:-"), ("out", "0vdc", "cbl2:2")]
    assert ("0vdc", "TB2:7", "TB5:2") in wires
    assert panel_strip.wires["3"] == [("in", "0vdc", "AS1:A2")]
    assert list(panel_strip.wires) == ["PE1", "PE2", "1", "2", "3", "4"]
    assert panel_strip.stops == [0, 6]
    # Sheet 3 prints the terminals of TB1, TB2 and TB3 in this order, with other numbers. It has
    # four empty terminals on TB2 too, which are not in the box.
    rows = {tag: assert_as_listed(built, found, tag) for tag in ("TB1", "TB2", "TB3")}
    assert {tag: " ".join(table.wires) for tag, table in rows.items()} == {
        "TB1": "1 2 3 4 5 6",
        "TB2": "1 2 3 4 5 6 7 8 9 10",
        "TB3": "1 2 3 4 5 6",
    }
    # Each group has a jumper, so a table has one less pair than terminals for each group.
    assert [len(table.joined) for table in rows.values()] == [3, 8, 4]
    assert rows["TB1"].joined == {frozenset(p) for p in (("1", "2"), ("3", "4"), ("5", "6"))}


@pytest.mark.parametrize("way", WAYS)
def test_each_table_is_the_terminal_list_on_every_paper(tmp_path: Path, way: str) -> None:
    built = panel(tmp_path, long=90)
    found = package(built, WAYS[way])
    assert [fault for page in found.pages for fault in faults(built, page)] == []
    pages = [page for page in found.pages if page.number == 3]
    assert [page.label for page in pages] == ["3", *(f"3.{n}" for n in range(1, len(pages)))]
    assert assert_as_listed(built, found, "X1").combs == set()
    x2 = assert_as_listed(built, found, "X2")
    assert x2.combs == {frozenset("34")}
    assert x2.earths == {"PE"}
    assert x2.stops == [0, 5, 8]
    assert assert_as_listed(built, found, "X4").stops == [0, 90]
    assert read(found, "X3").says == ["no terminals declared"]
    assert codes(found) == []


def test_a_table_that_is_too_wide_gets_a_warning_and_prints_its_name(tmp_path: Path) -> None:
    text = PANEL.format(first="", rows="", last=SHOWN, long=4).replace("levels = 2", "levels = 3")
    _, built = build_all(
        tmp_path, text.replace(", S=T", ", U=Terminals(TwoLevel(4), level=3), S=T")
    )
    assert not built.errors, built.errors
    assert_as_listed(built, package(built), "X1")
    found = package(built, WAYS["us letter portrait"])
    (warning,) = (each for each in found.findings if each.level != "info")
    assert warning.code == "page-crowded"
    assert "the table of X1 is too wide for the sheet" in warning.message
    assert read(found, "X1").says == ["too wide for this page"]
    assert [fault for page in found.pages for fault in faults(built, page)] == []
    assert_as_listed(built, found, "X2")


def test_a_far_end_is_inside_only_in_the_location_of_the_strip(tmp_path: Path) -> None:
    built = panel(tmp_path)
    table = read(package(built), "X4")
    # H1 is on the machine. L is an incoming line, and the build does not know where it is.
    assert [side for side, _, far in table.wires["1"] if far.startswith("H1")] == ["out"]
    assert [side for side, _, far in table.wires["2"] if far == "L"] == ["out"]
    assert [side for side, _, far in table.wires["2"] if far.startswith("R3")] == ["in"]


def test_drawn_at_names_each_place_and_its_level(tmp_path: Path) -> None:
    built = panel(tmp_path)
    found = package(built)
    first = read(found, "X1").drawn[0]
    assert [line.split(" (")[0] for line in first] == ["LEVEL 1", "LEVEL 2"]
    rows, shown = found.page("2"), found.page("3")
    # The page of the rows prints the name of each terminal at its symbol, such as X1-1.2, on the
    # line that the symbol is on.
    printed: dict[str, set[int]] = {}
    for text in printed_on(draw(built, rows)):
        line = min(range(1, 100), key=lambda n: abs(line_y(n) - text.y))
        printed.setdefault(text.text, set()).add(line)
    for tag in ("X1", "X2", "X4"):
        for marking, refs in read(found, tag).refs.items():
            lines = {column for ref in refs for _, _, column in cites(ref)}
            assert lines == printed.pop(f"{tag}-{marking}", set())
            # Each reference is a link to its page, and the border there numbers the line.
            assert {shown.cited[ref] for ref in refs} <= {"2"}
            assert lines <= rows.lines
    # The tables name every terminal that the page draws.
    assert [name for name in printed if name.startswith(("X1-", "X2-", "X4-"))] == []
    links = [i for i in draw(built, shown).items if isinstance(i, Group) and i.href]
    refs = [t for group in shown.tables for t in texts(group) if t.role == "xref"]
    assert len(links) == sum(t.text.count("(") for t in refs)
    assert {link.href for link in links} == {"2"}


HEADS = """\
from ferrule import *
from ferrule.hardware.generic import *
Project("Heads")
with Location("Panel"):
    P, M = Rail.supply("P", neutral="M", volts="24vdc")
    TB1 = Strip("TB1", T=Terminals(4, wires=60))
    R0 = ControlRelay("R0").pin(Return, TB1[2]).spare("contact")
{relays}
with Sheet("One"):
    with power(P): feed(TB1[1])
    with power(M): feed(TB1[2])
with Sheet("Two"):
    with power(TB1[1]): load(R0)
    with power(TB1[1], ret=M):
{loads}
with Sheet("Strips", show=[TB1]): ...
"""


def test_drawn_at_names_each_name_of_the_terminal_at_the_end_of_a_line(tmp_path: Path) -> None:
    count = range(1, 41)
    relays = "\n".join(f'    R{n} = ControlRelay("R{n}").spare("contact")' for n in count)
    loads_ = "\n".join(f"        load(R{n})" for n in count)
    _, built = build_all(tmp_path, HEADS.format(relays=relays, loads=loads_))
    assert not built.errors, built.errors
    found = package(built)
    refs = read(found, "TB1").refs
    # The pages print TB1-1 at a symbol, and "TB1-1 / P" at the head of a rail. TB1-2 stands where
    # the wire from R0 ends.
    printed: dict[str, list[tuple[str, int]]] = {"1": [], "2": [], "3": [], "4": []}
    for page in found.pages:
        for text in printed_on(draw(built, page)):
            if name := re.match(r"TB1-(\d)\b", text.text):
                line = min(range(1, 100), key=lambda n: abs(line_y(n) - text.y))
                printed[name[1]].append((page.label, line))
    named = {
        marking: [(sheet, line) for ref in each for sheet, _, line in cites(ref)]
        for marking, each in refs.items()
    }
    assert named == printed
    assert [sheet for sheet, _ in printed["1"]] == ["2", "3", "3"]
    assert [sheet for sheet, _ in printed["2"]] == ["2", "3"]
    # The rail goes on over a page cut, and its name there is no place of the terminal.
    assert any(glyph.kind == "from" for glyph in found.page("3.1").placed.grid.glyphs)


def test_a_table_changes_only_the_line_numbers_of_the_other_pages(tmp_path: Path) -> None:
    def rows(last: str) -> list[object]:
        built = panel(tmp_path, last=last)
        page = package(built).page("2")
        return [
            i
            for i in draw(built, page).items
            if not (isinstance(i, Group) and i.classes == ("border",))
        ]

    assert rows(SHOWN) == rows("")


def test_a_long_table_breaks_between_two_blocks(tmp_path: Path) -> None:
    built = panel(tmp_path, long=200)
    found = package(built)
    table = assert_as_listed(built, found, "X4")
    assert len(set(table.pages)) > 1
    heads = [
        [t.text for t in texts(group) if t.role in ("tag", "caption")]
        for page in found.pages
        for group in page.tables
        if group.data == (("strip", "X4"),)
    ]
    captions = ["INTERIOR", "WIRE", "WIRE", "EXTERIOR", "DRAWN AT"]
    assert heads == [["X4", *captions]] + [["X4 (continued)", *captions]] * (len(heads) - 1)
    assert found.page("3.1").title == "Strips (continued)"


def test_a_jumper_goes_on_over_a_break(tmp_path: Path) -> None:
    text = loads("A=Bank(120)", 2) + '\nwith Sheet("Strip", show=[TB]): ...\n'
    _, built = build_all(tmp_path, text)
    found = package(built)
    table = assert_as_listed(built, found, "TB")
    assert len(table.pages) > 1
    assert len(table.joined) == 119


@pytest.mark.parametrize(
    ("items", "counts"),
    [
        ("A=Bank([3] * 4)", {"3": 4}),
        ("A=Bank([3, 3]), J=Comb(), B=Bank([4], wires=4)", {"3": 2}),
    ],
)
def test_terminals_that_share_a_marking_are_one_row_with_their_count(
    tmp_path: Path, items: str, counts: dict[str, int]
) -> None:
    _, built = build_all(tmp_path, loads(items, 4) + '\nwith Sheet("Strip", show=[TB]): ...\n')
    table = assert_as_listed(built, package(built), "TB")
    assert table.counts == counts
    assert frozenset("3") in table.joined


def test_a_full_bank_has_a_row_under_the_strip_with_no_bar_to_it(tmp_path: Path) -> None:
    # The bank holds six wires, and the feed is one of them. The others end at the bank itself.
    text = loads("A=Bank(3), T=Terminals([8])", 9) + '\nwith Sheet("Strip", show=[TB]): ...\n'
    _, built = build_all(tmp_path, text)
    table = read(package(built), "TB")
    wires, joined = listed(built, "TB")
    assert list(table.wires) == ["1", "2", "3", "8", "A"]
    assert {mark: sorted(w[1:] for w in each) for mark, each in table.wires.items()} == {
        mark: sorted(each) for mark, each in wires.items()
    }
    assert joined - table.joined == {frozenset("3A")}


def test_a_full_bank_stands_on_its_own_level(tmp_path: Path) -> None:
    count = range(1, 10)
    text = PANEL.partition("Project(")[0] + "Project('Full')\nwith Location('Panel'):\n"
    text += '    P, M = Rail.supply("P", neutral="M", volts="24vdc")\n'
    text += '    X1 = Strip("X1", S=Terminals(TwoLevel(3)), Q=Bank(TwoLevel(3), level=2))\n'
    text += "".join(f'    R{n} = ControlRelay("R{n}").spare("contact")\n' for n in count)
    text += 'with Sheet("Rows"):\n    with power(P): feed(X1.Q)\n    with power(X1.Q, ret=M):\n'
    text += "".join(f"        load(R{n})\n" for n in count)
    _, built = build_all(tmp_path, text + 'with Sheet("Strips", show=[X1]): ...\n')
    table = read(package(built), "X1")
    assert table.levels == {"1.1": 1, "1.2": 2, "2.1": 1, "2.2": 2, "3.1": 1, "3.2": 2, "Q": 2}
    assert len(table.wires["Q"]) == 4
    assert [line.split(" (")[0] for line in table.drawn[-1]] == ["LEVEL 2"]


@pytest.mark.parametrize("preset", STYLES)
def test_a_sheet_with_rows_gets_a_page_of_its_own_for_the_tables(
    tmp_path: Path, preset: str
) -> None:
    built = panel(tmp_path, rows=", show=[X2]", last='with Sheet("Next"): ...')
    found = package(built, WAYS[f"{preset} 11x17 landscape"])
    assert [page.label for page in found.pages] == ["2", "2.1", "3"]
    assert [len(page.tables) for page in found.pages] == [0, 1, 0]
    assert_as_listed(built, found, "X2")
    assert codes(found) == []
    # The page draws no row of its sheet, because page 2 has them all.
    shown = found.page("2.1")
    # The word DRAFT above the border is the one text outside the groups.
    items = [i for i in draw(built, shown).items if i not in page_note("DRAFT")]
    drawn = [i.classes for i in items if isinstance(i, Group)]
    assert len(drawn) == len(items) == len(draw(built, shown).items) - 1
    assert set(drawn) == {("border",), ("strip",), ("reference",)}
    assert faults(built, shown) == []


@pytest.mark.parametrize(
    ("way", "shown", "pages"),
    [
        ("us 11x17 landscape", ["X2", "X4"], {"X2": ["3"], "X4": ["3"]}),
        # X1 is nearly as wide as the page, so it has no room right of the figure.
        ("us A4 landscape", ["X1"], {"X1": ["3.1"]}),
    ],
)
def test_a_table_stands_right_of_the_figures_of_its_page(
    tmp_path: Path, way: str, shown: list[str], pages: dict[str, list[str]]
) -> None:
    # The order of the show= doesn't matter here: the figures come first.
    last = f'with Sheet("Both", show=[{", ".join(shown)}, PS1]): ...'
    text = PANEL.format(first="", rows="", last=last, long=30)
    supply = '    PS1 = PowerSupply("PS1").pin({"L": L, "N": N, "PE": PE}).spare("+", "-")\n'
    _, built = build_all(tmp_path, text.replace("    R1 = ", f"{supply}    R1 = "))
    assert not built.errors, built.errors
    found = package(built, WAYS[way])
    (figure,) = found.page("3").figures
    assert figure.device == "PS1"
    for table in found.page("3").tables:
        left = min(text.x for text in table.items if isinstance(text, Text))
        assert left > figure.ink.x + figure.ink.w
    assert [fault for each in found.pages for fault in faults(built, each)] == []
    assert {tag: assert_as_listed(built, found, tag).pages for tag in shown} == pages


def test_the_build_writes_the_tables_in_the_svg_and_the_pdf(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(PANEL.format(first="", rows="", last=SHOWN, long=200), encoding="utf-8")
    main(["build", str(path)])
    text = (tmp_path / "panel.page-3.svg").read_text("utf-8")
    assert 'href="panel.page-2.svg"' in text
    assert (tmp_path / "panel.page-3.1.svg").is_file()
    pdf = PdfReader(BytesIO((tmp_path / "panel.package.pdf").read_bytes()), strict=True)
    assert "X2" in pdf.pages[2].extract_text()
    assert "X4 (continued)" in pdf.pages[3].extract_text()
    listed_rows = (tmp_path / "panel.terminals.csv").read_text("utf-8").splitlines()
    assert 'X2,Panel,3,,spare,"to X2:2, X2:4"' in listed_rows


BANKED_HEAD = """\
from ferrule import *
from ferrule.hardware.automationdirect import ADC_782_2C_24D, ADC_782_2C_SKT, RS4N_DE
from ferrule.hardware.generic import *

class Prox18(Sensor, connector=M12_4):
    part = "PROX18"
class M12Cord(Cordset, connector=M12_4):
    part = "CD12"

Project("Bank")
P, M = Rail.supply("P", neutral="M", volts="24vdc")
with Location("Panel"):
    TB1 = Strip("TB1", A=Bank(4), B=Bank(4))
    H1 = PilotLight("H1", color="red")
"""
# Drawings where the row draws a wire of a bank at another end than the wire has. The contact of a
# relay in a socket is drawn between its own ends. The wires of a sensor with a cordset end at the
# leads of the cordset, and those of an ice-cube relay at the screws of its socket.
BANKED = {
    "a relay in a module": """\
    K = RS4N_DE("K", relays="R1..R4").pin(Return, M).spare("ch[2]", "ch[3]", "ch[4]")
    R1, R2, R3, R4 = list(K.relays)
with Sheet("Rows"):
    with power(P, M): feed((TB1.A, TB1.B))
    with power(P):
        for each in (R1, R2, R3, R4): load(each)
    with power(TB1.A):
        with wire(R1("16")) as LIT: ...
    with power(LIT, ret=TB1.B): load(H1)
""",
    "a sensor with a cordset": """\
    R1 = ControlRelay("R1").spare("contact")
    PX1 = Prox18("PX1").mount(M12Cord())
    H1.spare()
with Sheet("Rows"):
    with power(P, M): feed((TB1.A, TB1.B))
    with power(TB1.A, ret=TB1.B), wire(PX1): load(R1)
""",
    "an ice-cube relay": """\
    CR1 = ADC_782_2C_24D("CR1").mount(ADC_782_2C_SKT()).spare("contact[2]")
with Sheet("Rows"):
    with power(P, M): feed((TB1.A, TB1.B))
    with power(TB1.A, ret=TB1.B):
        load(CR1)
        with wire(CR1.contact[1].no): load(H1)
""",
}


@pytest.mark.parametrize("drawing", BANKED)
@pytest.mark.parametrize("name", STYLES)
def test_a_bank_at_the_head_of_a_rail_prints_a_terminal_and_numbers_no_line(
    tmp_path: Path, name: str, drawing: str
) -> None:
    text = BANKED_HEAD + BANKED[drawing] + 'with Sheet("Strip", show=[TB1]): ...\n'
    _, built = build_all(tmp_path, text)
    assert not built.errors, built.errors
    found = package(built, STYLES[name])
    assert found.findings == ()
    rows = found.page("2")
    prints = [text.text for text in printed_on(draw(built, rows))]
    assert not [text for text in prints if re.match("TB1[:-][AB]", text)]
    # The table refers to each terminal that a wire of the rows ends at, and to no bank.
    ends = {str(end) for wire in built.wires for end in (wire.start, wire.end)}
    used = {end.removeprefix("TB1:") for end in ends if end.startswith("TB1:")}
    refs = read(found, "TB1").refs
    assert {marking for marking, each in refs.items() if each and "(not drawn)" not in each} == used
    if STYLES[name].border != "zones":
        cited = {line for each in refs.values() for ref in each for _, _, line in cites(ref)}
        every = (text.text for page in found.pages for text in printed_on(draw(built, page)))
        cited |= {line for text in every for page, _, line in cites(text) if page == "2"}
        assert set(rows.lines) == cited
