"""The page of devtools/pages.py, which `make pages` writes."""

from __future__ import annotations

import json
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import compared
import pages

PUMP = ("us", "pump")
PLAIN = ("us", "rails, a part, only, 1 lines")
BROKEN = ("us", "rails, a part, first, 1 lines")


def test_the_page_shows_what_the_code_of_the_two_versions_draws(tmp_path: Path) -> None:
    tree, out = tmp_path / "tree", tmp_path / "out"
    skip = shutil.ignore_patterns("__pycache__", "*.pdf")
    for folder in ("src", "tests", "examples"):
        shutil.copytree(pages.ROOT / folder, tree / folder, ignore=skip)
    style = tree / "src" / "ferrule" / "style.py"
    text = style.read_text(encoding="utf-8")
    higher = re.sub(r'("breaker_rise": )\(.+?,', r"\1(1,", text)
    assert higher != text
    style.write_text(higher, encoding="utf-8")
    # The hashes of the copy are wrong both ways. The pump has the ones from before its breakers
    # changed, and the drawing that did not change has one that no code draws.
    hashes = tree / "tests" / "unbroken_pages.json"
    held = json.loads(hashes.read_text(encoding="utf-8"))
    held["us"][PLAIN[1]] = ["0" * 16]
    hashes.write_text(json.dumps(held), encoding="utf-8")
    with (tree / "tests" / "test_unbroken.py").open("a", encoding="utf-8") as file:
        file.write(f"\ntexts_by_id[{BROKEN[1]!r}] = '1 / 0'\n")

    said = pages.compare(tree, pages.ROOT, "main", out, keys=[PUMP, PLAIN, BROKEN])

    # Only the first of the pump's three pages has a breaker, and the plain drawing has none.
    assert said == (
        "Pages that differ from main: 1. Pages that are the same: 3. Errors while drawing: 1."
    )
    page = (out / "compare.html").read_text(encoding="utf-8")
    assert f"{BROKEN[1]}, us, could not be drawn at main: ZeroDivisionError: division" in page
    headings = ["<h2>Could not be drawn</h2>", "<h2>pump, us</h2>", "<h3>Page 2</h3>"]
    assert re.findall("<h[23]>.*?</h[23]>", page) == headings
    files = sorted(file.name for file in (out / "svg").iterdir())
    assert files == ["1-both.svg", "1-new.svg", "1-old.svg"]
    both = ET.parse(out / "svg" / "1-both.svg").getroot()
    before, after = both.findall(f"{{{compared.SVG_NS}}}g")
    for copy in (before, after):
        inked = [e for found in compared.shapes(copy).values() for e in found]
        own = {e.get("class") for e in inked if "same" not in e.get("class", "").split()}
        # The arcs of the breakers, and their tags, which stand above the arcs.
        assert own == {"symbol", "tag"}


def test_a_page_in_only_one_version_is_shown_alone() -> None:
    old = pages.Drawing(*PUMP, {"2": "a", "3": "b"})
    new = pages.Drawing(*PUMP, {"2": "a", "2.1": "c", "3": "d"})
    heading = "pump, us (2 pages at main, 3 in this tree)"
    assert list(pages._pairs(PUMP, old, new, "main")) == [
        pages.Pair(heading, "2.1", None, "c"),
        pages.Pair(heading, "3", "b", "d"),
    ]
    assert [p.new for p in pages._pairs(PUMP, old, None, "main")] == [None, None]


def test_a_commit_without_the_styles_is_too_old(tmp_path: Path) -> None:
    assert pages.too_old(tmp_path)
    assert not pages.too_old(pages.ROOT)


def _page(wire: str = "A", pen: int = 1, width: int = 144, height: int = 72) -> str:
    return (
        f'<svg xmlns="{compared.SVG_NS}" width="{width / 72}in" height="{height / 72}in"'
        f' viewBox="0 0 {width} {height}"><style>\n.line{{stroke-width:{pen}}}\n</style>'
        f'<g data-wire="{wire}"><line class="line" x1="10" y1="60" x2="20" y2="60"/></g></svg>'
    )


def test_a_change_of_a_name_that_does_not_print_is_no_change_of_the_look() -> None:
    assert compared.changed(_page(wire="A"), _page(wire="B")) == []
    # A wider pen changes every line that it draws.
    points = compared.changed(_page(pen=1), _page(pen=2))
    assert set(points) == {(10, 60), (20, 60)}
    # The picture shows the part of the page around them.
    assert pages._part(points, 144, 72) == "#svgView(viewBox(0.0,0.0,144.0,72.0))"


def test_an_overlay_has_room_for_both_sizes_of_paper(tmp_path: Path) -> None:
    wide, high = _page(width=144, height=72), _page(width=72, height=144)
    assert compared.size(compared.overlay(wide, high)) == (144, 144)
    for name, text in (("wide", wide), ("high", high)):
        (tmp_path / name).write_text(text, encoding="utf-8")
    pair = pages.Pair("pump, us", "2", "wide", "high")
    pages._write([pair], [], "", "main", tmp_path / "out", tmp_path)
    page = (tmp_path / "out" / "compare.html").read_text(encoding="utf-8")
    assert "The size of the paper differs." in page
    assert "Both look the same" not in page
