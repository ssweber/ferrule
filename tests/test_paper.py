"""Draw pages on each size of paper, in landscape and in portrait (`Style.sheet_size`, `Style.sheet_layout`)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import replace
from functools import cache
from io import BytesIO
from pathlib import Path
from typing import Literal

import page_drawings as drawings
import pytest
from crossed import cross
from page_checks import cites, package_faults
from pypdf import PdfReader
from test_grid import PUMP, TUMBLER
from test_shapes import _record
from ways import WAYS, sized

import ferrule
from ferrule import fonts
from ferrule.built import BuiltProject
from ferrule.cli import main
from ferrule.frame import Frame
from ferrule.grid.nets import check_pages
from ferrule.grid.page import Package, draw, package
from ferrule.pdf import pdf
from ferrule.scene import Group, Item, Text
from ferrule.style import PAPERS, PRESETS, STYLE, Style

Layout = Literal["landscape", "portrait"]
LAYOUTS: dict[str, Layout] = {"landscape": "landscape", "portrait": "portrait"}
MM = 72 / 25.4
# The width and the height of each size in landscape, in points. ISO 216 states the sizes of A3
# and A4 in millimeters.
SIZES = {
    "11x17": (1224, 792),
    "letter": (792, 612),
    "legal": (1008, 612),
    "A3": (420 * MM, 297 * MM),
    "A4": (297 * MM, 210 * MM),
}
EXAMPLES = {"tumbler": TUMBLER, "pump": PUMP}
TEXTS = {
    "eighteen rows": drawings.panel(drawings.block(1, 18)),
    "twelve motors": drawings.motors(12),
    "a block with a figure on two sheets": drawings.TWO_SHEETS,
    "five outputs": drawings.outputs(5),
    "eight outputs": drawings.outputs(8),
}
DRAWINGS = {name: name for name in (*EXAMPLES, *TEXTS)}
# The ways whose circuits run down the page.
UPRIGHT = ("iec", "us-upright")
ELSEWHERE = "list the device in the `show=` of another sheet"
WIDER = "choose a wider sheet with `sheet_size` or `sheet_layout` in ferrule.toml"
TALLER = WIDER.replace("wider", "taller")
FEWER = f"move some of the rows, or of the devices in `show=`, to another sheet, or {WIDER}"


def no_room(name: str, way: str, size: str, layout: Layout) -> list[str]:
    """Return the pages of the drawing *name* with a row that has no room between the left edge and the figures.

    Each of them gets an error. The whole box of PLC1 stands beside the rows of
    sheet 4. Letter and legal paper are 17 points wider than A4 in portrait, and an upright
    row fits there.
    """
    if name != "tumbler" or layout != "portrait" or (way in UPRIGHT and size != "A4"):
        return []
    return ["4"] if size in ("A4", "letter", "legal") else []


def long_title(name: str, size: str, layout: Layout) -> list[str]:
    """Return the pages of the drawing *name* with a title that is wider than its cell.

    That is "DC & TB Blocks (continued)" on portrait A4.
    """
    return ["3.1"] if (name, size, layout) == ("tumbler", "A4", "portrait") else []


def on(style: Style, size: str, layout: Layout) -> Style:
    return replace(style, sheet_size=PAPERS[size], sheet_layout=layout)


@cache
def built_of(name: str) -> BuiltProject:
    """Return the drawing *name* of `DRAWINGS`, built."""
    return ferrule.build(
        ferrule.record(EXAMPLES[name]) if name in EXAMPLES else _record(TEXTS[name])
    )


def drawn(text: str, style: Style) -> Package:
    return package(ferrule.build(_record(text)), style)


def texts(items: tuple[Item, ...]) -> Iterator[Text]:
    """Yield each text of *items*, with those of the groups."""
    for item in items:
        if isinstance(item, Text):
            yield item
        elif isinstance(item, Group):
            yield from texts(item.items)


@pytest.mark.parametrize("layout", LAYOUTS.values())
@pytest.mark.parametrize("size", SIZES)
def test_a_page_has_the_size_of_its_paper(size: str, layout: Layout) -> None:
    """The style, the scene and the page box of the PDF have the same size."""
    wide, high = SIZES[size] if layout == "landscape" else reversed(SIZES[size])
    style, built = on(STYLE, size, layout), built_of("pump")
    assert (style.page_width, style.page_height) == pytest.approx((wide, high))
    scenes = [(page.label, draw(built, page)) for page in package(built, style).pages]
    pages = PdfReader(BytesIO(pdf(scenes, built.project, style)), strict=True).pages
    assert len(pages) == len(scenes)
    for (_, scene), page in zip(scenes, pages, strict=True):
        assert (scene.width, scene.height) == (style.page_width, style.page_height)
        box = page.mediabox
        assert (box.left, box.bottom) == (0, 0)
        # The PDF writes two decimals of a point.
        assert (float(box.width), float(box.height)) == pytest.approx((wide, high), abs=0.005)


@pytest.mark.parametrize(
    ("name", "way", "size", "layout"),
    cross(DRAWINGS, {name: name for name in WAYS}, {name: name for name in SIZES}, LAYOUTS),
)
def test_a_drawing_draws_on_each_paper(name: str, way: str, size: str, layout: Layout) -> None:
    """Each wire is drawn, and each text stands inside the paper, clear of the others.

    Only the pages of `no_room()` have an error, and only those of
    `long_title()` a `title-crowded` warning. The texts of a sheet with an
    error may stand on others, with a warning for each.
    """
    built, style = built_of(name), on(WAYS[way], size, layout)
    found = package(built, style)
    for sheet in built.sheets:
        if sheet.blocks:
            grids = [page.placed.grid for page in found.pages if page.number == sheet.number]
            assert check_pages(grids, built, sheet) == []
    assert package_faults(built, found, style) == []
    assert "page-mismatch" not in {f.code for f in found.findings}
    titles = [f.problem for f in found.findings if f.code == "title-crowded"]
    pages = [re.findall(r"on page (\S+),", each)[0] for each in titles]
    assert pages == long_title(name, size, layout)
    errors = [f for f in found.findings if f.level == "error"]
    for error in errors:
        if way in UPRIGHT:
            assert (error.code, error.hint) == ("row-not-drawn", f"{ELSEWHERE}, or {WIDER}")
        else:
            hint = f"make the texts of the row shorter, or {ELSEWHERE}, or {WIDER}"
            assert (error.code, error.hint) == ("row-too-wide", hint)
    pages = [re.findall(r"fits on sheet ([\d.]+)\. ", f.problem)[0] for f in errors]
    assert pages == no_room(name, way, size, layout), errors
    failed = {int(page.split(".")[0]) for page in pages}
    for each in found.findings:
        if each.code == "page-crowded":
            assert int(re.findall(r"on page (\d+)", each.problem)[0]) in failed, each.problem
            assert each.hint == f"{FEWER}. The page draws either way"
    frame = Frame(style)
    for page in found.pages:
        if page.number in failed:
            continue
        items = draw(built, page).items
        rows = [i for i in items if not (isinstance(i, Group) and "border" in i.classes)]
        for text in texts(tuple(rows)):
            if text.text == page.note:
                continue
            box = fonts.box(text, style)
            assert frame.inner.x <= box.x and frame.inner.y <= box.y, (page.label, text.text)
            assert box.x + box.w <= frame.inner.x + frame.inner.w, (page.label, text.text)
            assert box.y + box.h <= frame.title.y, (page.label, text.text)


@pytest.mark.parametrize("layout", LAYOUTS.values())
@pytest.mark.parametrize("size", SIZES)
def test_each_zone_has_room_for_its_mark(size: str, layout: Layout) -> None:
    style = on(STYLE, size, layout)
    wide = (style.page_width - 2 * style.margin) / style.zone_columns
    high = (style.page_height - 2 * style.margin) / len(style.zone_rows)
    marks = [*style.zone_rows, *map(str, range(1, style.zone_columns + 1))]
    longest = max(fonts.text_width(mark, "zone", style) for mark in marks)
    assert longest + 2 * style.clear_gap < wide
    assert style.types["zone"].size + 2 * style.clear_gap < high


def test_a_figure_that_is_too_tall_for_the_paper_is_a_warning() -> None:
    built, a4 = ferrule.build(_record(drawings.card(14))), on(PRESETS["us"], "A4", "landscape")
    found = package(built, sized(a4, height=330))
    told = [f for f in found.findings if f.code == "page-crowded"]
    # Sheets 2 and 3 both list K1.
    assert [f.problem.split(", ")[0] for f in told] == ["on page 2", "on page 3"]
    for each in told:
        assert each.level == "warning"
        assert "the figure of K1 is too tall for the sheet" in each.problem
        assert each.hint == f"{TALLER}. The page draws either way"
    # The same figures fit on a larger sheet.
    larger = package(built, a4)
    assert "page-crowded" not in {f.code for f in larger.findings}


def test_a_figure_that_is_too_wide_for_the_paper_is_a_warning() -> None:
    """The figure reaches past the right edge of the sheet."""
    text = drawings.cards(range(1, 2), description="long word " * 14)
    (told,) = drawn(text, on(PRESETS["us"], "A4", "portrait")).findings
    assert told.code == "page-crowded"
    assert "the figure of K1 is too wide for the sheet" in told.problem
    assert told.hint == (f"shorten the description of K1, or {WIDER}. The page draws either way")
    assert drawn(text, on(PRESETS["us"], "A4", "landscape")).findings == ()


def test_too_many_figures_on_a_sheet_are_one_warning() -> None:
    """Each remedy of the hint clears the warning: another sheet, and a wider one."""
    style, every = on(PRESETS["us"], "A4", "portrait"), drawings.cards(range(1, 25))
    # With a row beside them, the figures of the sheet have one page.
    row = "    with power(P, ret=N): load(PL1)\n"
    beside = every.replace("with Sheet(", '    PL1 = PilotLight("PL1")\nwith Sheet(')
    beside = beside.replace("]): ...\n", "]):\n" + row)
    (told,) = (f for f in drawn(beside, style).findings if "too many figures" in f.problem)
    assert (told.code, told.level) == ("page-crowded", "warning")
    assert "so there is no room for K17, K18" in told.problem
    assert told.hint == f"{FEWER}. The page draws either way"
    # Without the row, they go on in more columns and on more pages.
    assert drawn(every, style).findings == ()
    assert len(drawn(every, style).pages) > 1


@pytest.mark.parametrize("way", UPRIGHT)
def test_the_hint_for_a_row_that_does_not_fit_beside_the_figures_works(way: str) -> None:
    """The row is one contact and one coil, so no hint says to split it."""
    built = built_of("tumbler")
    found = package(built, on(WAYS[way], "A4", "portrait")).findings
    assert {f.hint for f in found if f.level == "error"} == {f"{ELSEWHERE}, or {WIDER}"}
    wider = package(built, on(WAYS[way], "A4", "landscape")).findings
    assert not [f for f in wider if f.level == "error"]
    text = EXAMPLES["tumbler"].read_text("utf-8")
    assert text.count(", show=[PLC1]") == 1
    moved = text.replace(", show=[PLC1]", "") + 'with Sheet("PLC", show=[PLC1]): ...\n'
    apart = package(
        ferrule.build(ferrule.record(EXAMPLES["tumbler"], source=moved)),
        on(WAYS[way], "A4", "portrait"),
    )
    assert not [f for f in apart.findings if f.level == "error"]


@pytest.mark.parametrize("layout", LAYOUTS.values())
@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("way", ["us", "iec"])
def test_a_block_with_many_outputs_draws_on_each_paper(way: str, size: str, layout: Layout) -> None:
    """The figure of the block is on the first page, and each box names it (#543)."""
    found = drawn(drawings.outputs(20), on(WAYS[way], size, layout))
    assert not [f for f in found.findings if f.level == "error" or f.code == "page-crowded"]
    # Each page but the last holds two rows or more.
    assert len(found.pages) <= 10
    for page in found.pages:
        texts = [entry.text for entry in page.placed.entries if entry.mark == "figure"]
        assert texts and all(cites(text) == [text] for text in texts)
        assert {text[1:].split("-")[0] for text in texts} == {"2"}


@pytest.mark.parametrize(
    ("text", "style"),
    [
        (drawings.outputs(5), on(WAYS["iec"], "A4", "portrait")),
        (TEXTS["eighteen rows"], on(WAYS["iec"], "letter", "landscape")),
        (TEXTS["eighteen rows"], on(WAYS["us"], "letter", "landscape")),
    ],
    ids=["figures", "wide", "tall"],
)
def test_the_hint_for_a_split_block_works(text: str, style: Style) -> None:
    """The warning goes when each line of the hint starts a block."""
    (told,) = drawn(text, style).findings
    assert told.code == "block-split-between-rows"
    assert told.problem.startswith("this block doesn't fit on one sheet, and")
    lines = text.splitlines()
    head = lines[told.where.line - 1]
    for line in sorted(map(int, re.findall(r"\d+", told.hint)), reverse=True):
        lines.insert(line - 1, head)
    assert drawn("\n".join(lines) + "\n", style).findings == ()


def test_the_hint_for_a_row_beside_a_wide_figure_works() -> None:
    """A name in the row would not help, because the row is one contact and one light."""
    text = drawings.outputs(4, "long word " * 10)
    found = drawn(text, on(WAYS["iec-level"], "letter", "landscape")).findings
    wide = [f for f in found if f.code == "row-too-wide"]
    assert {f.level for f in wide} == {"error", "info"}
    # A sheet breaks its columns at one place on every page, so the infos are about the other rows.
    errors = {f.hint for f in wide if f.level == "error"}
    assert errors == {f"make the texts of the row shorter, or {ELSEWHERE}, or {WIDER}"}
    assert drawn(text, WAYS["iec-level"]).findings == ()


def test_a_hint_names_no_larger_sheet_when_there_is_none() -> None:
    """11x17 in landscape is the widest sheet."""
    found = drawn(drawings.cards(range(1, 2), description="long word " * 40), STYLE).findings
    (told,) = [f for f in found if "the figure of K1" in f.problem]
    assert told.hint == "shorten the description of K1. The page draws either way"


def test_the_build_writes_the_pages_on_the_paper_of_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pump.py").write_text(PUMP.read_text("utf-8"), "utf-8")
    settings = 'style = "iec"\nsheet_size = "A4"\nsheet_layout = "portrait"\n'
    (tmp_path / "ferrule.toml").write_text(settings, "utf-8")
    assert main(["build", "pump.py"]) == 0
    for page in PdfReader(tmp_path / "pump.package.pdf").pages:
        assert (float(page.mediabox.width), float(page.mediabox.height)) == (595.28, 841.89)
    svgs = list(tmp_path.glob("pump.page-*.svg"))
    assert svgs
    for path in svgs:
        assert 'width="8.27in" height="11.69in" viewBox="0 0 595.28 841.89"' in path.read_text(
            "utf-8"
        )
