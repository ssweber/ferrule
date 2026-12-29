"""The text of an arrow that goes on to other sheets, on level pages and on upright ones.

On an upright page the text stands under the arrow, level and centered on
its line: the name and the number of the line first, and then the
references, which break into lines. It stands before the loads, so it moves
no load and no rail.
"""

from __future__ import annotations

import re
from itertools import pairwise

import pytest
import test_shapes as shapes
from crossed import cross
from page_checks import cites
from ways import STYLES, WAYS

import ferrule
from ferrule import fonts
from ferrule.frame import Frame
from ferrule.grid.cells import cells_of
from ferrule.grid.layers import AtSlot, Entry
from ferrule.grid.page import Package, package
from ferrule.grid.place import reworded
from ferrule.grid.placed import Placed
from ferrule.scene import Text
from ferrule.style import PRESETS, Style
from ferrule.xref import NOT_DRAWN

IEC = PRESETS["iec"]
SHORT, LONG = "X", "GUARDS_CLOSED_AND_LOCKED"

# The rows of the first sheet, with NAME for the name that goes on to the other sheets.
HEAD = "    with power(P, ret=N1):\n"
ROW = "        with wire(LS3.no) as NAME: ...\n"
BEFORE, AFTER = (
    "        with wire(LS1.no): load(R1)\n",
    "        with wire(LS4.no): load(R4)\n",
)
ROWS = {
    "between two loads": HEAD + BEFORE + ROW + AFTER,
    "the first line of the page": HEAD + ROW + AFTER,
    "the last line of the page": HEAD + BEFORE + ROW,
    "alone": HEAD + ROW,
    "a row that feeds a load too": HEAD + ROW.replace("...", "load(R1)") + AFTER,
    "three arrows side by side": HEAD
    + ROW
    + "        with wire(LS5.no) as NAME_2: ...\n        with wire(LS6.no) as NAME_3: ...\n",
    "beside a motor": "    with power(L1, L2, L3):\n        with wire(CB1): load(MTR1)\n"
    + HEAD
    + ROW,
    "a color on the wire beside it": HEAD
    + '        with wire(LS1.no("14", color="VIO")): load(R1)\n'
    + ROW
    + AFTER.replace("LS4.no", 'LS4.no("15", color="VIO")'),
    "a comment beside it": HEAD
    + BEFORE
    + '        comment("Test the guards once a week")\n'
    + ROW
    + AFTER,
    "nine contacts": HEAD
    + BEFORE
    + ROW.replace("LS3.no", ", ".join(f"LS{n}.no" for n in (2, 3, *range(5, 12))))
    + AFTER,
}
THREE_LINES = (
    "    with power(L1, L2, L3):\n"
    "        with wire(CB1) as NAME: ...\n"
    "        with wire(CB2): load(MTR1)\n"
)
# The PLC stands on the end of its cable, as one box over the rows after the arrow.
INPUTS = (
    HEAD + ROW + "".join(f"        with wire(LS{n}.no): sense(PLC1.x[{n}])\n" for n in (1, 2, 4))
)


def goes_on(rows: str, sheets: int, name: str = SHORT) -> str:
    """Return a drawing with *rows* on its first sheet, and a block from *name* on each of *sheets* more."""
    loads, back = (["MTR2"], "") if rows == THREE_LINES else (["R2"], ", ret=N1")
    names = [name]
    if "NAME_2" in rows:
        loads, names = ["R2", "R5", "R6"], [name, f"{name}_2", f"{name}_3"]
    text = shapes.drawing(rows.replace("NAME", name) + f"# {' '.join(loads)}\n")
    for n in range(1, sheets + 1):
        text += f'with Sheet("To {n}"):\n'
        for each, load in zip(names, loads, strict=True):
            text += f"    with power({each}{back}): load({load})\n"
    return text


def drawn(text: str, style: Style = IEC) -> Package:
    """Return the pages of *text*, whose build and pages have no error."""
    built = ferrule.build(shapes._record(text))
    found = package(built, style)
    assert [f.concise() for f in (*built.findings, *found.findings) if f.level == "error"] == []
    return found


def arrows(page: Placed) -> dict[int, tuple[Text, list[Text]]]:
    """Return the name and the lines of references of each arrow of *page*, by the index of its glyph."""
    found: dict[int, tuple[Text, list[Text]]] = {}
    for index, glyph in enumerate(page.grid.glyphs):
        if glyph.kind == "arrow":
            held: dict[str, list[Text]] = {"rail": [], "refs": []}
            for put in page.puts:
                at = page.entries[put.entry].at
                if isinstance(at, AtSlot) and at.glyph == index:
                    held[at.name] += put.texts
            (name,) = held["rail"]
            found[index] = name, held["refs"]
    return found


def sheets_named(refs: list[Text]) -> list[int]:
    """Return the number of the sheet that each reference of *refs* names, in order."""
    return [int(word[1:].split("-")[0]) for text in refs for word in cites(text.text)]


def tip(page: Placed, index: int) -> float:
    """Return where the line of arrow *index* ends, along the lines."""
    pin = page.glyphs[index].pin("in", 0)
    assert pin is not None
    return page.flow.along(pin.x, pin.y)


def places(page: Placed, kinds: tuple[str, ...]) -> list[tuple[float, float]]:
    """Return the middle of each glyph of *page* whose kind is in *kinds*."""
    return [page.middle(g.track, g.column) for g in page.grid.glyphs if g.kind in kinds]


@pytest.mark.parametrize(
    ("rows", "sheets", "name", "way"),
    cross(
        {**ROWS, "three lines": THREE_LINES},
        {"1": 1, "3": 3, "8": 8, "20": 20},
        {"short": SHORT, "long": LONG},
        WAYS,
    ),
)
def test_an_arrow_to_other_sheets_draws_clean(rows, sheets: int, name: str, way: Style) -> None:
    """No text of the page touches another one, a symbol or a line, and none leaves the frame."""
    shapes.check_grid(goes_on(rows, sheets, name), way)


@pytest.mark.parametrize("long_first", [False, True])
@pytest.mark.parametrize("sheets", [1, 4, 8, 20])
@pytest.mark.parametrize("way", WAYS.values(), ids=WAYS)
def test_no_reference_stands_under_the_long_name_of_the_next_arrow(
    way: Style, sheets: int, long_first: bool
) -> None:
    long = "REAR_GUARD_CLOSED_AND_LOCKED"
    names = [long, SHORT] if long_first else [SHORT, long]
    rows = HEAD + "".join(
        f"        with wire(LS{n + 1}.no) as {x}: ...\n" for n, x in enumerate(names)
    )
    text = shapes.drawing(rows + "# R1 R2\n")
    for n in range(sheets):
        text += f'with Sheet("To {n}"):\n    with power({SHORT}, ret=N1): load(R1)\n'
    text += f'with Sheet("Last"):\n    with power({long}, ret=N1): load(R2)\n'
    shapes.check_grid(text, way)


@pytest.mark.parametrize("way", WAYS.values(), ids=WAYS)
def test_an_arrow_beside_a_box_over_several_rows_draws_clean(way: Style) -> None:
    shapes.check_grid(goes_on(INPUTS, 3), way)


@pytest.mark.parametrize(
    ("rows", "sheets", "name"),
    cross(ROWS, {"1": 1, "3": 3, "8": 8, "20": 20}, {"short": SHORT, "long": LONG}),
)
def test_the_text_stands_under_its_arrow_and_reads_name_number_references(
    rows: str, sheets: int, name: str
) -> None:
    found = drawn(goes_on(rows, sheets, name))
    pages = [page.placed for page in found.pages if page.number == found.pages[0].number]
    held = [(page, index, *texts) for page in pages for index, texts in arrows(page).items()]
    assert len(held) == (3 if "NAME_2" in rows else 1)
    for page, index, title, refs in held:
        glyph = page.grid.glyphs[index]
        assert title.text == f"{glyph.text} {page.grid.cells[cells_of(glyph)[0]].number}"
        first = found.pages[0].number + 1
        assert sheets_named(refs) == list(range(first, first + sheets))
        box = page.glyphs[index].box
        assert {(text.x, text.anchor, text.angle) for text in (title, *refs)} == {
            (box.x + box.w / 2, "middle", 0)
        }
        # The lines of text stand one under the other, and the first is under the arrow.
        tops = [fonts.box(text, IEC).y for text in (title, *refs)]
        assert box.y + box.h < tops[0] and tops == sorted(set(tops))
    for page in pages:
        ends = {tip(page, index) for index in arrows(page)}
        assert len(ends) <= 1, "the arrows of a page end at one height"


@pytest.mark.parametrize("rows", [ROWS["between two loads"], ROWS["the last line of the page"]])
@pytest.mark.parametrize("sheets", [1, 3, 8, 20])
def test_the_text_moves_no_load_no_rail_and_no_line(rows: str, sheets: int) -> None:
    """The page is the one that the shortest text gives, but for the arrow."""
    least = drawn(goes_on(rows, 1)).pages[0].placed
    page = drawn(goes_on(rows, sheets, "GUARD_CLOSED")).pages[0].placed
    assert places(page, ("end", "rail", "part")) == places(least, ("end", "rail", "part"))
    # The text ends before the first text of a load, which is the name of its pin.
    ((_, refs),) = arrows(page).values()
    loads = [i for i, glyph in enumerate(page.grid.glyphs) if glyph.kind == "end"]
    last = fonts.box(refs[-1], IEC)
    for put in page.puts:
        at = page.entries[put.entry].at
        if isinstance(at, AtSlot) and at.glyph in loads:
            assert all(last.y + last.h < fonts.box(text, IEC).y for text in put.texts)


def gaps(text: str) -> list[float]:
    """Return the distances between the lines of the first page of *text*."""
    built = ferrule.build(shapes._record(text))
    tracks = package(built, IEC).pages[0].placed.tracks
    return [b.at - a.at for a, b in pairwise(tracks)]


@pytest.mark.parametrize(
    "rows", [ROWS["between two loads"], ROWS["three arrows side by side"], INPUTS]
)
def test_the_lines_beside_an_arrow_stand_no_further_apart_than_beside_a_load(rows: str) -> None:
    loads = iter(("R6", "R7", "R8"))
    loaded = re.sub(r" as NAME\w*: \.\.\.", lambda _: f": load({next(loads)})", rows)
    # The page with a box holds more rows than the three that are compared.
    apart = zip(gaps(goes_on(rows, 3))[:3], gaps(shapes.drawing(loaded))[:3], strict=True)
    assert all(gap <= normal + 0.01 for gap, normal in apart)


def test_a_name_wider_than_its_room_moves_the_lines_apart() -> None:
    long = goes_on(ROWS["three arrows side by side"], 3, LONG)
    names = [name for name, _ in arrows(drawn(long).pages[0].placed).values()]
    wide = [fonts.text_width(name.text, name.role, IEC) for name in names]
    for gap, one, two in zip(gaps(long)[-2:], wide, wide[1:], strict=False):
        room = (one + two) / 2 + IEC.label_gap
        assert room <= gap <= room + 2 * IEC.grid


@pytest.mark.parametrize("rows", ["between two loads", "the last line of the page"])
def test_the_references_use_the_room_up_to_the_lines_beside_them(rows: str) -> None:
    page = drawn(goes_on(ROWS[rows], 20)).pages[0].placed
    ((_, refs),) = arrows(page).values()
    counts = [len(cites(text.text)) for text in refs]
    assert min(counts[:-1]) >= 3
    wide = max(fonts.text_width(text.text, text.role, IEC) for text in refs)
    assert wide > IEC.label_room


def test_a_row_as_long_as_the_page_keeps_its_arrow_on_the_page() -> None:
    """The text stands beside the loads there, because the page has no room for it before them."""
    rows = ROWS["nine contacts"].replace("...", "load(R3)")
    found = drawn(goes_on(rows, 3, "GUARD_CLOSED"))
    assert not any(page.continued for page in found.pages)
    page = found.pages[0].placed
    ((name, refs),) = arrows(page).values()
    (load, *_) = places(page, ("end",))
    (rail,) = {y for x, y in places(page, ("rail",)) if y > load[1]}
    assert name.y > load[1] - IEC.label_room
    assert fonts.box(refs[-1], IEC).y < rail


def test_a_reference_that_is_not_drawn_stays_on_one_line() -> None:
    page = drawn(goes_on(ROWS["alone"], 8)).pages[0].placed
    ((index, (_, refs)),) = arrows(page).items()
    at = AtSlot(index, "refs")
    (entry,) = [i for i, each in enumerate(page.entries) if each.at == at]
    said = f"(2-A-2) {NOT_DRAWN} (4-A-2) {NOT_DRAWN}"
    new = reworded(page, {entry: Entry("references", at, said)})
    ((_, lines),) = arrows(new).values()
    assert " ".join(text.text for text in lines) == said
    assert all(text.text.count("(") == text.text.count(")") for text in lines)
    # No reference goes without a message when a page draws more arrows than its rows make.
    many = " ".join(["(12-A-12)"] * 40)
    with pytest.raises(AssertionError, match="takes more lines"):
        reworded(page, {entry: Entry("references", at, many)})
    assert refs


@pytest.mark.parametrize("way", ["us", "iec-level"])
def test_the_references_of_an_arrow_on_a_level_page_stand_after_its_name(way: str) -> None:
    """They stand on one line, or one under the other where the rail of the loads ends their room."""
    for rows, count in (("alone", 1), ("between two loads", 8)):
        page = drawn(goes_on(ROWS[rows], 8, LONG), STYLES[way]).pages[0].placed
        ((name, refs),) = arrows(page).values()
        assert len(refs) == count
        assert name.y == refs[0].y
        assert len({text.x for text in refs}) == 1
        assert sheets_named(refs) == list(range(3, 11))


def test_a_text_on_the_first_or_the_last_line_stays_in_the_frame() -> None:
    room = Frame(IEC).room()
    for rows in ("alone", "the first line of the page", "the last line of the page"):
        page = drawn(goes_on(ROWS[rows], 20, LONG)).pages[0].placed
        for name, refs in arrows(page).values():
            for box in (fonts.box(text, IEC) for text in (name, *refs)):
                assert room.x <= box.x and box.x + box.w <= room.x + room.w
