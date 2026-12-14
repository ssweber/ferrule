"""Each page of a drawing whose sheets each fit on one page draws the SVG that it drew when the hashes were recorded.

`unbroken_pages.json` holds the hashes of each preset of `PRESETS`, by its
name. For each preset, it holds Tumbler, the pump and each drawing of
`tests/test_shapes.py` whose sheets each fit on one page in that preset,
with the first 16 hex digits of the SHA-256 of each page's SVG. Each page
is a page of the package that `ferrule.grid.page` draws in the preset.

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
from ferrule.grid.page import draw, package
from ferrule.style import PRESETS, Style
from ferrule.svg import svg

PINNED = Path(__file__).with_name("unbroken_pages.json")


def texts() -> dict[str, str]:
    """Return the text of Tumbler, the pump and each drawing of `tests/test_shapes.py`, by name."""
    examples = Path(__file__).parent.parent / "examples"
    found = {
        name: (examples / name / f"{name}.py").read_text(encoding="utf-8")
        for name in ("tumbler", "pump")
    }
    for case in shapes._cases():
        found[case.id] = case.values[0]  # ty: ignore[missing-attribute]
    return found


def hashes(text: str, folder: Path, style: Style) -> tuple[list[str], bool]:
    """Return the hash of each page of *text* in *style*, and whether each sheet fits on one page."""
    path = folder / "panel.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    found = package(built, style)
    pages = [
        hashlib.sha256(svg(draw(built, page, style)).encode()).hexdigest()[:16]
        for page in found.pages
    ]
    return pages, not any(page.continued for page in found.pages)


PAGES: dict[str, dict[str, list[str]]] = json.loads(PINNED.read_text(encoding="utf-8"))
texts_by_id = texts()


@pytest.mark.parametrize(
    ("preset", "name"),
    [(preset, name) for preset in sorted(PAGES) for name in sorted(PAGES[preset])],
)
def test_a_page_of_a_drawing_whose_sheets_each_fit_on_one_page_draws_as_before(
    preset: str, name: str, tmp_path: Path
) -> None:
    assert hashes(texts_by_id[name], tmp_path, PRESETS[preset])[0] == PAGES[preset][name]


def test_the_file_pins_each_preset() -> None:
    assert sorted(PAGES) == sorted(PRESETS)


if __name__ == "__main__":
    import tempfile

    out: dict[str, dict[str, list[str]]] = {}
    with tempfile.TemporaryDirectory() as folder:
        for preset, style in PRESETS.items():
            out[preset] = {}
            for name, text in texts_by_id.items():
                found, plain = hashes(text, Path(folder), style)
                if plain:
                    out[preset][name] = found
    with PINNED.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1, sort_keys=True)
        f.write("\n")
    counts = ", ".join(f"{len(names)} in {preset}" for preset, names in out.items())
    print(f"wrote {counts} to {PINNED}", file=sys.stderr)
