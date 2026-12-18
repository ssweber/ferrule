"""Each page of the pinned drawings draws the SVG that it drew when the hashes were recorded.

`unbroken_pages.json` holds a list of drawings for each way of `WAYS`: the
level pages of each preset of `PRESETS`, the upright pages of the iec
preset, and some upright pages of the us preset. Each list but the last
holds Tumbler, the pump and the drawings of `tests/test_shapes.py`. The level lists leave out a drawing that has a
sheet on several pages. The upright list holds those too, because the cut
of an upright page differs most from the cut of a level one. The last list
holds only Tumbler and the pump. It is there for the hops, because the iec
preset draws a crossing without one. The file
holds the first 16 hex digits of the SHA-256 of each page's SVG. Each page
is a page of the package that `ferrule.grid.page` draws.

Before decisions #189, the file held the pages that `ferrule.layout` drew,
in the default style with the border of the iec preset. #189 moved every
page to the grid, so every hash comes from the code of #189 or later. The
file left out Tumbler before, because the layout drew arrows and brackets
on its sheets. The grid draws each sheet of Tumbler on one page, so the
file holds it too. The hashes of the `iec` preset were recorded from the
code of #199.

A later change that moves anything on these pages on purpose fails this
test. Write the file again from the code of that change, and say why in
the commit:

    uv run python tests/test_unbroken.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest
import test_shapes as shapes

import ferrule
from ferrule.flow import LEVEL, UPRIGHT, Flow
from ferrule.grid.page import draw, package
from ferrule.style import PRESETS, Style
from ferrule.svg import svg

WAYS: dict[str, tuple[Style, Flow]] = {
    **{name: (style, LEVEL) for name, style in PRESETS.items()},
    "iec-upright": (PRESETS["iec"], UPRIGHT),
    "us-upright": (PRESETS["us"], UPRIGHT),
}
"""The style of each list of the file, and which way the lines of its pages run."""

EXAMPLES = ("tumbler", "pump")

PINNED = Path(__file__).with_name("unbroken_pages.json")


def texts() -> dict[str, str]:
    """Return the text of Tumbler, the pump and each drawing of `tests/test_shapes.py`, by name."""
    examples = Path(__file__).parent.parent / "examples"
    found = {
        name: (examples / name / f"{name}.py").read_text(encoding="utf-8") for name in EXAMPLES
    }
    for case in shapes._cases():
        found[case.id] = case.values[0]  # ty: ignore[missing-attribute]
    return found


def names(way: str) -> list[str]:
    """Return the names of the drawings that the list of *way* can hold."""
    return list(EXAMPLES if way == "us-upright" else texts_by_id)


def hashes(text: str, folder: Path, way: str) -> tuple[list[str], bool]:
    """Return the hash of each page of *text* drawn the way *way*, and whether each sheet fits on one page."""
    style, flow = WAYS[way]
    path = folder / "panel.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    found = package(built, style, flow)
    pages = [
        hashlib.sha256(svg(draw(built, page, style)).encode()).hexdigest()[:16]
        for page in found.pages
    ]
    return pages, not any(page.continued for page in found.pages)


PAGES: dict[str, dict[str, list[str]]] = json.loads(PINNED.read_text(encoding="utf-8"))
texts_by_id = texts()


@pytest.mark.parametrize(
    ("way", "name"),
    [(way, name) for way in sorted(PAGES) for name in sorted(PAGES[way])],
)
def test_each_page_of_a_pinned_drawing_draws_as_before(way: str, name: str, tmp_path: Path) -> None:
    assert hashes(texts_by_id[name], tmp_path, way)[0] == PAGES[way][name]


def test_the_file_pins_each_way() -> None:
    assert sorted(PAGES) == sorted(WAYS)


@pytest.mark.parametrize("way", ["iec-upright", "us-upright"])
def test_an_upright_list_leaves_no_drawing_out(way: str) -> None:
    assert sorted(PAGES[way]) == sorted(names(way))


if __name__ == "__main__":
    import tempfile

    out: dict[str, dict[str, list[str]]] = {}
    with tempfile.TemporaryDirectory() as folder:
        for way, (_, flow) in WAYS.items():
            out[way] = {}
            for name in names(way):
                found, plain = hashes(texts_by_id[name], Path(folder), way)
                if plain or flow == UPRIGHT:
                    out[way][name] = found
    with PINNED.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1, sort_keys=True)
        f.write("\n")
    counts = ", ".join(f"{len(held)} in {way}" for way, held in out.items())
    print(f"wrote {counts} to {PINNED}", file=sys.stderr)
