"""The faults of drawings that mix the rows whose terminals, cores and shared pins several rows can draw.

`MIXED_COUNTS` holds the known faults of `mixed_shapes.mixed()`, and
`NAMED_FAULTS` those of the small drawings. A fix fails the old
expectation. Run this file as a script to print the counts of the code:

    uv run python tests/test_mixed.py
"""

from __future__ import annotations

import hashlib
from collections import Counter

import pytest
import test_shapes as shapes
from crossed import HYPOTHESIS, cross
from mixed_shapes import NAMED, again, drawing, mixed
from test_grid import _mutations_are_reported
from ways import STYLES, WAYS, sized

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.cells import Glyph, Grid
from ferrule.grid.nets import check_pages
from ferrule.grid.page import package
from ferrule.grid.sheet import composed
from ferrule.style import PRESETS, Style

SEEDS, BATCH = 300, 25
# Letter paper, one way for each preset. Nearly every sheet of `mixed()` takes several pages on it.
SMALL = {"us": sized(PRESETS["us"], 792, 612), "iec": sized(PRESETS["iec"], 612, 792)}

# The faults of each small drawing, the same in both presets, with the issue that covers them, if one does.
NAMED_FAULTS: dict[str, tuple[str, dict[str, int]]] = {
    "a later row whose last names a block uses": ("no issue yet", {"repeated": 3}),
    "two rows into one input on a module": ("no issue yet", {"again": 1}),
    "rows that leave a card at one pin with another row between": (
        "no issue yet",
        {"twice": 1, "again": 3},
    ),
    "a row through one relay of a jumpered base": ("#693", {"undrawn": 3}),
    "a block that starts at a pin that a bank feeds": ("#694", {"undrawn": 1}),
    "two blocks from a name that ends at a terminal": ("#712", {"undrawn": 1}),
}

# The faults of `mixed()`, by the first seed of a batch, the same in both presets. Each value
# counts the faults of each kind and ends with a hash of the seed and the text of each fault.
# "again" comes from `mixed_shapes.again()`, and the other kinds from `ferrule.grid.nets`.
MIXED_COUNTS: dict[int, tuple[dict[str, int], str]] = {
    0: ({"again": 13, "false": 7, "twice": 4, "undrawn": 12}, "81a83cad"),
    25: ({"again": 8, "false": 9, "repeated": 1, "twice": 2, "undrawn": 8}, "d071b161"),
    50: ({"again": 19, "false": 6, "repeated": 1, "twice": 5, "undrawn": 7}, "9d9775ab"),
    75: ({"again": 23, "false": 8, "repeated": 2, "twice": 5, "undrawn": 6}, "849cffe7"),
    100: ({"again": 8, "false": 10, "repeated": 2, "twice": 2, "undrawn": 21}, "fe326420"),
    125: ({"again": 23, "false": 7, "twice": 6, "undrawn": 11}, "9e3480c2"),
    150: ({"again": 14, "false": 5, "repeated": 4, "twice": 4, "undrawn": 13}, "abd71153"),
    175: ({"again": 22, "false": 3, "repeated": 3, "twice": 6, "undrawn": 7}, "301da07f"),
    200: ({"again": 9, "false": 9, "twice": 2, "undrawn": 10}, "79cc9694"),
    225: ({"again": 22, "false": 6, "repeated": 3, "twice": 6, "undrawn": 12}, "8853b141"),
    250: ({"again": 12, "false": 6, "twice": 3, "undrawn": 13}, "b5957ca5"),
    275: ({"again": 11, "false": 5, "repeated": 2, "twice": 3, "undrawn": 15}, "42e2a137"),
}

# The faults of the pages of `mixed()` on small paper, by the seed.
SMALL_COUNTS: dict[int, dict[str, int]] = {
    0: {"twice": 1, "false": 1, "again": 3},
    10: {"undrawn": 3},
    30: {"false": 1},
    40: {"false": 1},
    60: {"twice": 1, "false": 2, "again": 3},
    90: {"again": 1},
    100: {"undrawn": 1},
    110: {"undrawn": 1},
    120: {"false": 1},
    140: {"false": 1},
    150: {"undrawn": 3},
    170: {"false": 1},
    190: {"twice": 1, "again": 3},
    210: {"again": 1},
    220: {"undrawn": 3, "again": 1},
    230: {"undrawn": 1, "false": 1},
    240: {"undrawn": 1, "false": 1},
    250: {"twice": 1, "again": 3},
    270: {"undrawn": 1},
    280: {"false": 1},
    290: {"undrawn": 3, "again": 1},
}


def _built(text: str) -> BuiltProject:
    built = ferrule.build(shapes._record(text))
    assert [f.concise() for f in built.errors] == []
    return built


def _faults(built: BuiltProject, pages: dict[int, list[Grid]]) -> list[tuple[str, str]]:
    """Return the faults of *pages*, which holds the pages of each sheet of *built* by its number."""
    found = []
    for sheet in built.sheets:
        if held := pages.get(sheet.number):
            found += [(f.kind, f.text) for f in check_pages(held, built, sheet)]
            found += again(held, built, sheet)
    return found


def whole(built: BuiltProject, style: Style) -> list[tuple[str, str]]:
    """Return the faults of each sheet of *built*, drawn as one page."""
    ladders = [sheet for sheet in built.sheets if sheet.blocks]
    return _faults(built, {s.number: [composed(built, s, style)] for s in ladders})


def paged(built: BuiltProject, style: Style) -> list[tuple[str, str]]:
    """Return the faults of the pages that ferrule draws of *built*."""
    pages: dict[int, list[Grid]] = {}
    for page in package(built, style).pages:
        if page.placed.grid.cells:
            pages.setdefault(page.number, []).append(page.placed.grid)
    return _faults(built, pages)


def _counts(first: int, style: str) -> tuple[dict[str, int], str]:
    """Return the entry of `MIXED_COUNTS` for the batch that starts at *first*."""
    lines = [
        f"{seed} {kind} {text}"
        for seed in range(first, first + BATCH)
        for kind, text in whole(_built(mixed(seed)), STYLES[style])
    ]
    digest = hashlib.sha256("\n".join(sorted(lines)).encode()).hexdigest()[:8]
    return dict(sorted(Counter(line.split()[1] for line in lines).items())), digest


@pytest.mark.parametrize("style", ["us", "iec"])
@pytest.mark.parametrize("name", NAMED)
def test_a_small_mixed_drawing_has_only_its_known_faults(name: str, style: str) -> None:
    found = Counter(kind for kind, _ in whole(_built(NAMED[name]), STYLES[style]))
    assert found == NAMED_FAULTS.get(name, ("", {}))[1]


def _is_output(glyph: Glyph) -> bool:
    """Say whether *glyph* is a box of PLC2 that shows outputs."""
    return glyph.device == "PLC2" and (glyph.pins[0][0] or "").startswith("Y")


# The names of the pins on the two sides of the box of PLC2, from the top down.
BOXES = {
    "returns that leave a card at one pin": [[("Y1", "V1"), ("Y2", None), ("Y3", None)]],
    "rows that leave a card at one pin": [[("Y1", "V1"), ("Y2", None), ("Y3", None)]],
    "rows behind switches that leave a card at one pin": [
        [("Y1", "V1"), ("Y2", None), ("Y3", None)]
    ],
    "returns that leave a card with no module at one pin": [
        [("Y1", "V1"), ("Y2", None), ("Y3", None)]
    ],
    "rows that leave a card at two pins": [
        [("Y3", "V1"), ("Y5", "V2"), ("Y4", None), ("Y6", None)]
    ],
    # The two boxes stand apart, so each of them shows the pin.
    "rows that leave a card at one pin with another row between": [
        [("Y1", "V1")],
        [("Y2", "V1"), ("Y3", None)],
    ],
}


@pytest.mark.parametrize(("name", "style"), cross({name: name for name in BOXES}, WAYS))
def test_the_rows_through_a_card_share_one_box_that_shows_a_shared_pin_once(
    name: str, style: Style
) -> None:
    built = _built(NAMED[name])
    page = composed(built, built.sheets[-1], style)
    found = sorted((g.track, g.pins) for g in page.glyphs if _is_output(g))
    assert [list(pins) for _, pins in found] == BOXES[name]


@pytest.mark.parametrize("name", [name for name in BOXES if name.startswith("returns")])
@pytest.mark.parametrize("style", ["us", "iec"])
def test_the_check_reports_each_lost_line_of_returns_that_share_a_pin(
    name: str, style: str
) -> None:
    _mutations_are_reported(_built(NAMED[name]), STYLES[style])


@pytest.mark.parametrize("name", [name for name in BOXES if not name.endswith("between")])
@pytest.mark.parametrize("style", ["us", "iec"])
def test_a_page_that_ends_in_the_box_of_a_card_has_no_fault(name: str, style: str) -> None:
    # The box takes two pages on this paper. Only the first of them shows the shared pin.
    small = sized(STYLES[style], *((1000, 250) if style == "us" else (300, 1000)))
    built = _built(NAMED[name])
    pages = [page.placed.grid for page in package(built, small).pages if page.placed.grid.cells]
    assert sum(_is_output(glyph) for page in pages for glyph in page.glyphs) > 1
    assert paged(built, small) == []


@pytest.mark.parametrize("style", ["us", "iec"])
def test_a_shared_pin_with_no_way_for_a_second_line_stands_twice(style: str) -> None:
    # The build has an error, because one return leaves V1 to N1 and the other to LS1. A line from
    # the V1 of the first to LS1 would run along the line to N1.
    pins = (
        "    R1.pin(Return, And(PLC2.y[1], N1))\n    R2.pin(Return, And(PLC2.y[2], LS1.no, N1))\n"
    )
    rows = "    with power(P, ret=N1):\n        load(R1)\n        load(R2)\n"
    built = ferrule.build(shapes._record(drawing(rows + pins, ("PLC2",))))
    assert [f.code for f in built.errors] == ["pin-two-points"]
    assert composed(built, built.sheets[-1], STYLES[style]).problems == ()


@pytest.mark.parametrize("style", ["us", "iec"])
@pytest.mark.parametrize(
    "first", [0, *(pytest.param(n, marks=HYPOTHESIS) for n in range(BATCH, SEEDS, BATCH))]
)
def test_mixed_drawings_have_only_known_faults(first: int, style: str) -> None:
    assert _counts(first, style) == MIXED_COUNTS[first]


@pytest.mark.parametrize(
    "seed", [0, 10, *(pytest.param(n, marks=HYPOTHESIS) for n in range(20, SEEDS, 10))]
)
def test_mixed_drawings_on_small_paper_have_only_known_faults(seed: int) -> None:
    assert _small(seed) == SMALL_COUNTS.get(seed, {})


def _named(name: str) -> dict[str, int]:
    return dict(Counter(kind for kind, _ in whole(_built(NAMED[name]), STYLES["us"])))


def _batch(first: int) -> tuple[dict[str, int], str]:
    return _counts(first, "us")


def _small(seed: int) -> dict[str, int]:
    style = SMALL["us" if seed % 20 else "iec"]
    return dict(Counter(kind for kind, _ in paged(_built(mixed(seed)), style)))


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(4) as pool:
        for made, keys in (
            (_named, list(NAMED)),
            (_batch, range(0, SEEDS, BATCH)),
            (_small, range(0, SEEDS, 10)),
        ):
            for key, value in zip(keys, pool.map(made, keys), strict=True):
                print(f"    {key!r}: {value!r},")
