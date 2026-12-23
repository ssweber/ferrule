"""The links of the pages: a click on a cross-reference opens the page that it names.

The tests read the references from the texts of a drawn page, as a reader
does. So a reference that the code that draws the links overlooks fails a
test.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote

import page_drawings as pages_of
import pytest
from pypdf import PdfReader
from ways import WAYS

import ferrule
from ferrule import fonts
from ferrule.cli import main
from ferrule.grid.page import draw, package
from ferrule.pdf import pdf
from ferrule.scene import Box, Group, Item, Scene, Text
from ferrule.style import STYLE, Style
from ferrule.svg import svg

EXAMPLES = Path(__file__).parent.parent / "examples"
SVG = "{http://www.w3.org/2000/svg}"

# A reference, by line or by zone, such as "(3-09)" or "(4.1-B-7)".
REFERENCE = re.compile(r"\((\d+(?:\.\d+)?)(?:-[A-K])?-\d+\)")

DRAWINGS = {
    "the pump": (EXAMPLES / "pump/pump.py").read_text(encoding="utf-8"),
    "Tumbler": (EXAMPLES / "tumbler/tumbler.py").read_text(encoding="utf-8"),
    "a sheet on three pages": pages_of.panel(pages_of.block(1, 40), pages_of.HORN),
    "names that go on": pages_of.ret_rows(range(1, 9), range(9, 12)),
    "a block on two sheets": pages_of.TWO_SHEETS,
    "a block on several pages": pages_of.card(30),
}


def scenes_of(text: str, folder: Path, style: Style) -> list[Scene]:
    path = folder / "panel.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    return [draw(built, page) for page in package(built, style).pages]


def flat(item: Item) -> Iterator[Item]:
    """Yield *item*, and each item inside it."""
    yield item
    if isinstance(item, Group):
        for child in item.items:
            yield from flat(child)


def links(scene: Scene) -> list[tuple[Box, str]]:
    """Return the area and the page of each link of *scene*."""
    groups = [each for item in scene.items for each in flat(item) if isinstance(each, Group)]
    found = [(group.box, group.href) for group in groups if group.href is not None]
    return [(box, page) for box, page in found if box is not None]


def references(scene: Scene) -> list[tuple[Text, str]]:
    """Return each reference that *scene* prints: the text that it is in, and the page that it names."""
    texts = [each for item in scene.items for each in flat(item) if isinstance(each, Text)]
    return [(text, each[1]) for text in texts for each in REFERENCE.finditer(text.text)]


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", DRAWINGS)
def test_each_reference_has_one_link_over_its_text_to_the_page_that_it_names(
    name: str, way: str, tmp_path: Path
) -> None:
    style = WAYS[way]
    scenes = scenes_of(DRAWINGS[name], tmp_path, style)
    labels = [scene.page for scene in scenes]
    assert len(set(labels)) == len(labels)
    assert any(links(scene) for scene in scenes)
    for scene in scenes:
        left = links(scene)
        for text, page in references(scene):
            around = fonts.box(text, style)
            over = [
                (box, to)
                for box, to in left
                if to == page
                and around.x - 0.01 <= box.x
                and box.x + box.w <= around.x + around.w + 0.01
                and around.y - 0.01 <= box.y
                and box.y + box.h <= around.y + around.h + 0.01
            ]
            assert over, f"{text} on page {scene.page} has no link to page {page}"
            left.remove(over[0])
        assert not left
        found = links(scene)
        assert all(page in labels for _, page in found)
        assert not any(a.meets(b) for n, (a, _) in enumerate(found) for b, _ in found[:n])


def test_the_drawings_have_each_kind_of_reference(tmp_path: Path) -> None:
    """One text has two references, one is the note of a figure, and one names an extra page."""
    names = ("Tumbler", "a sheet on three pages", "a block on several pages")
    scenes = [each for name in names for each in scenes_of(DRAWINGS[name], tmp_path, WAYS["us"])]
    found = [each for scene in scenes for each in references(scene)]
    assert any(len(REFERENCE.findall(text.text)) > 1 for text, _ in found)
    assert any(text.text.startswith("rest: ") for text, _ in found)
    assert any("." in page for _, page in found)
    assert {text.anchor for text, _ in found} == {"start", "middle", "end"}
    assert all(text.role == "xref" for text, _ in found)


@pytest.mark.parametrize("angle", [0, -90])
@pytest.mark.parametrize("anchor", ["start", "middle", "end"])
def test_the_pieces_of_a_text_fill_its_box(anchor: str, angle: float) -> None:
    text = Text(50, 80, "(2-08) (4.1-06)", "xref", anchor, angle)  # ty: ignore[invalid-argument-type]
    whole = fonts.box(text)
    first, second = fonts.piece_box(text, 0, 6), fonts.piece_box(text, 7, 15)
    space = fonts.space("xref")
    assert (first.w, first.h) != (second.w, second.h)
    if angle:
        # The text reads from the bottom up.
        assert first.y + first.h == pytest.approx(whole.y + whole.h)
        assert first.y - space == pytest.approx(second.y + second.h)
        assert second.y == pytest.approx(whole.y)
    else:
        assert first.x == pytest.approx(whole.x)
        assert first.x + first.w + space == pytest.approx(second.x)
        assert second.x + second.w == pytest.approx(whole.x + whole.w)


def annotations(data: bytes) -> list[list[tuple[list[float], int]]]:
    """Return the area of each link of each page of *data*, and the index of the page that it opens."""
    reader = PdfReader(BytesIO(data), strict=True)
    index = {page.indirect_reference: n for n, page in enumerate(reader.pages)}
    found: list[list[tuple[list[float], int]]] = []
    for page in reader.pages:
        found.append([])
        for each in page.get("/Annots", ()):
            link = each.get_object()
            assert link["/Subtype"] == "/Link" and link["/Border"] == [0, 0, 0]
            to, fit = link["/Dest"]
            assert fit == "/Fit"
            found[-1].append(([float(v) for v in link["/Rect"]], index[to.indirect_reference]))
    return found


@pytest.mark.parametrize("way", ["us", "iec"])
def test_a_link_of_the_pdf_opens_its_page(way: str, tmp_path: Path) -> None:
    scenes = scenes_of(DRAWINGS["a block on several pages"], tmp_path, WAYS[way])
    labels = [scene.page for scene in scenes]
    data = pdf([(scene.page, scene) for scene in scenes], "T", WAYS[way])
    for scene, found in zip(scenes, annotations(data), strict=True):
        wanted = links(scene)
        assert [to for _, to in found] == [labels.index(page) for _, page in wanted]
        for (area, _), (box, _) in zip(found, wanted, strict=True):
            top = scene.height - box.y
            assert area == pytest.approx([box.x, top - box.h, box.x + box.w, top], abs=0.01)


def test_a_reference_to_a_page_that_is_not_written_is_no_link(tmp_path: Path) -> None:
    scenes = scenes_of(DRAWINGS["a block on two sheets"], tmp_path, STYLE)
    first = scenes[0]
    others = [page for _, page in links(first) if page != first.page]
    assert others
    (found,) = annotations(pdf([("", first)], "T"))
    assert len(found) == len(links(first)) - len(others)
    # With no files, the page is what it would be with no links at all.
    plain = Scene(
        first.width,
        first.height,
        tuple(i for i in first.items if not (isinstance(i, Group) and i.href)),
        fit_dashes=True,
    )
    assert svg(first) == svg(plain)
    assert "<a " not in svg(first)
    one = ET.fromstring(svg(first, files={others[0]: "other.svg"}))
    assert {a.attrib["href"] for a in one.iter(f"{SVG}a")} == {"other.svg"}


def test_a_link_of_an_svg_page_names_the_file_of_its_page(tmp_path: Path) -> None:
    path = tmp_path / "wash #1.py"
    path.write_text(DRAWINGS["a block on two sheets"], encoding="utf-8")
    main(["build", str(path)])
    files = sorted(tmp_path.glob("*.svg"))
    assert [file.name for file in files] == ["wash #1.page-2.svg", "wash #1.page-3.svg"]
    for file in files:
        root = ET.fromstring(file.read_text(encoding="utf-8"))
        printed = [
            page for text in root.iter(f"{SVG}text") for page in REFERENCE.findall(text.text or "")
        ]
        opened = [unquote(a.attrib["href"]) for a in root.iter(f"{SVG}a")]
        assert printed
        assert sorted(opened) == sorted(f"wash #1.page-{page}.svg" for page in printed)
        for link in root.iter(f"{SVG}a"):
            # The link has no text, so no browser colors or underlines one.
            assert [each.tag.removeprefix(SVG) for each in link.iter()] == ["a", "g", "rect"]
