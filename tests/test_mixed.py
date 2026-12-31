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
from crossed import HYPOTHESIS
from mixed_shapes import NAMED, again, mixed
from ways import STYLES, sized

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.cells import Grid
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
    "returns that leave a card at one pin": ("#702", {"repeated": 1, "twice": 1, "again": 6}),
    "rows that leave a card at one pin": ("#702", {"twice": 1, "again": 6}),
    "a row through one relay of a jumpered base": ("#693", {"undrawn": 3}),
    "a block that starts at a pin that a bank feeds": ("#694", {"undrawn": 1}),
    "two blocks from a name that ends at a terminal": ("#712", {"undrawn": 1}),
}

# The faults of `mixed()`, by the first seed of a batch, the same in both presets. Each value
# counts the faults of each kind and ends with a hash of the seed and the text of each fault.
# "again" comes from `mixed_shapes.again()`, and the other kinds from `ferrule.grid.nets`.
MIXED_COUNTS: dict[int, tuple[dict[str, int], str]] = {
    0: ({"again": 34, "false": 7, "repeated": 3, "twice": 10, "undrawn": 12}, "891f99ea"),
    25: ({"again": 50, "false": 9, "repeated": 6, "twice": 12, "undrawn": 8}, "58e4006b"),
    50: ({"again": 40, "false": 6, "repeated": 4, "twice": 10, "undrawn": 7}, "c7934ff1"),
    75: ({"again": 41, "false": 8, "repeated": 5, "twice": 9, "undrawn": 6}, "ce5f89aa"),
    100: ({"again": 35, "false": 10, "repeated": 5, "twice": 9, "undrawn": 21}, "e410876f"),
    125: ({"again": 50, "false": 7, "repeated": 1, "twice": 10, "undrawn": 11}, "8603413a"),
    150: ({"again": 27, "false": 5, "repeated": 5, "twice": 6, "undrawn": 13}, "c0f5bc78"),
    175: ({"again": 55, "false": 3, "repeated": 8, "twice": 13, "undrawn": 7}, "69a96ee3"),
    200: ({"again": 24, "false": 9, "repeated": 1, "twice": 5, "undrawn": 10}, "a34e6aa5"),
    225: ({"again": 44, "false": 6, "repeated": 6, "twice": 10, "undrawn": 12}, "40259e75"),
    250: ({"again": 27, "false": 6, "repeated": 2, "twice": 6, "undrawn": 13}, "ac552870"),
    275: ({"again": 25, "false": 5, "repeated": 3, "twice": 7, "undrawn": 15}, "59de2aca"),
}

# The faults of the pages of `mixed()` on small paper, by the seed.
SMALL_COUNTS: dict[int, dict[str, int]] = {
    0: {"twice": 1, "false": 1, "again": 3},
    10: {"repeated": 2, "undrawn": 3, "twice": 2, "again": 6},
    20: {"twice": 1, "again": 3},
    30: {"false": 1},
    40: {"twice": 1, "false": 1, "again": 6},
    60: {"twice": 1, "false": 2, "again": 3},
    70: {"repeated": 1, "twice": 1, "again": 6},
    90: {"again": 1},
    100: {"twice": 1, "undrawn": 1, "again": 3},
    110: {"undrawn": 1},
    120: {"twice": 1, "false": 1, "again": 6},
    130: {"twice": 1, "again": 6},
    140: {"false": 1},
    150: {"undrawn": 3},
    160: {"twice": 1, "again": 3},
    170: {"false": 1, "again": 1},
    190: {"twice": 1, "again": 3},
    210: {"again": 1},
    220: {"undrawn": 3, "again": 1},
    230: {"undrawn": 1, "false": 1},
    240: {"undrawn": 1, "false": 1},
    250: {"twice": 1, "again": 3},
    270: {"undrawn": 1},
    280: {"false": 1},
    290: {"undrawn": 3, "again": 2},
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
