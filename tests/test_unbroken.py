"""Each sheet with no page break and no arrow draws the SVG that it drew when the hashes were recorded.

`unbroken_pages.json` holds, for the pump example and each drawing of `tests/test_shapes.py`
whose sheets all fit on one page and print no arrow and no bracket, the
first 16 hex digits of the SHA-256 of each page's SVG.

The rail arrows of decisions #157 were first checked against commit
8128b25, the base of #157, with `Style.arrow` set to 4: the drawings of
that set drew the same SVG, byte for byte. #157 then fixed the y of each
page's first row, which moves every sheet. The file then had 390
entries, the pump and 389 drawings.

Decisions #158 added the figure of each device drawn as a block. The pump
and the 96 drawings with a supply draw a figure now, so their hashes come
from the code of #158. The other 293 drawings kept the hashes of #157.

Decisions #176 put every line on a grid of 0.1 inch, which moves every
sheet, so every hash comes from the code of #176. The file then had 394
entries, the pump and 393 drawings.

A wire number then moved one grid unit clear of each hop of its line,
which changed 173 of the hashes. One more drawing fits on one page, because
a page counts only the lines that its parts print. The file has 395
entries, the pump and 394 drawings.

Decisions #178 put each figure on the grid of the rows, which changed the
hashes of the pump and of the 96 drawings with a supply.

Decisions #180 made the us preset the default, which prints line numbers
in the border. These sheets draw with the border of the iec preset, which
prints zones alone, and their hashes are the hashes of #178. So the test
also shows that this border draws each of these sheets as #178 drew it.
#180 also keeps wide text on a rail, or the tag of a part that starts a
block, right of the column of line numbers with every border. That moves a
rail or a part with such text, with this border too, but none of these
sheets has one. `tests/test_border.py` shows that each border places every
part in the same place.

Decisions #183 made the iec preset draw the IEC symbols. The style of
these sheets is the default style with the border of the iec preset, so
they draw the ANSI symbols. The iec preset was that style before #183.

Decisions #179 prints a device's pin on a terminal symbol as the device's
tag, a space and the pin, such as "CB4 2T1". The symbol printed "CB4-2T1"
before. That changed the hashes of the 93 drawings with such a symbol. The
layout places each of their parts and lines as before.

A later change that moves anything on these sheets on purpose fails this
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
from ferrule.ladder import draw_sheet
from ferrule.layout import layout
from ferrule.style import IEC, Style
from ferrule.svg import svg

ZONES = Style(border=IEC)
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


def hashes(text: str, folder: Path) -> tuple[list[str], bool]:
    """Return the hash of each page of *text*, and whether every sheet is one page with no arrow."""
    path = folder / "panel.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    plans = layout(built, ZONES).sheets
    found = [
        hashlib.sha256(svg(draw_sheet(built, plan, ZONES)).encode()).hexdigest()[:16]
        for plan in plans
    ]
    plain = all(
        plan.extra == 0
        and not plan.brackets
        and not any(m.kind in ("from", "to", "down") for m in plan.marks)
        for plan in plans
    )
    return found, plain


PAGES: dict[str, list[str]] = json.loads(PINNED.read_text(encoding="utf-8"))
texts_by_id = texts()


@pytest.mark.parametrize("name", sorted(PAGES))
def test_a_sheet_with_no_break_and_no_arrow_draws_as_before(name: str, tmp_path: Path) -> None:
    assert hashes(texts_by_id[name], tmp_path)[0] == PAGES[name]


if __name__ == "__main__":
    import tempfile

    out: dict[str, list[str]] = {}
    with tempfile.TemporaryDirectory() as folder:
        for name, text in texts_by_id.items():
            found, plain = hashes(text, Path(folder))
            if plain:
                out[name] = found
    with PINNED.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1, sort_keys=True)
        f.write("\n")
    print(f"wrote {len(out)} drawings to {PINNED}", file=sys.stderr)
