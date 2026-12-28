"""Measure how much clear paper each text of a page has around it.

`near_texts()` returns each text that another text or a stroke comes too
near. It reads the scene that `draw()` returns, so it needs no help from
`ferrule.grid.overlaps.overlaps()`, which the build uses for its findings.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from ferrule import fonts, scene
from ferrule.built import BuiltProject
from ferrule.grid.layers import AtSlot
from ferrule.grid.page import Page, draw
from ferrule.scene import Box, Group, Item, Shape, Text

# Two sums of sizes that should be equal can differ by this much.
EPS = 1e-6


@dataclass(frozen=True)
class Near:
    """A text that stands `gap` points from the nearest other thing, or on it when `gap` is 0 or less.

    `kind` names the kind of the text, and `other` the kind of the text
    beside it, or "line".
    """

    kind: str
    other: str
    text: str
    beside: str
    gap: float


def grown(box: Box, by: float) -> Box:
    """Return *box* with *by* more on each side."""
    return Box(box.x - by, box.y - by, box.w + 2 * by, box.h + 2 * by)


def apart(a: Box, b: Box) -> float:
    """Return the space between two boxes, along the page or down it, whichever is larger."""
    return max(b.x - a.x - a.w, a.x - b.x - b.w, b.y - a.y - a.h, a.y - b.y - b.h)


def items_of(items: Iterable[Item]) -> Iterator[Text | Shape]:
    """Yield each text and each stroke of *items*, without the border."""
    for item in items:
        if isinstance(item, Group):
            if "border" not in item.classes:
                yield from items_of(item.items)
        else:
            yield item


def kinds(page: Page) -> dict[Text, str]:
    """Return the kind of each text in the rows of *page*: its layer, and the slot that it stands at."""
    found: dict[Text, str] = {}
    for put in page.placed.puts:
        entry = page.placed.entries[put.entry]
        name = entry.layer
        if isinstance(entry.at, AtSlot):
            name = f"{entry.at.name}/{entry.at.pin}" if entry.at.pin else entry.at.name
        found |= dict.fromkeys(put.texts, name)
    return found


def near_texts(built: BuiltProject, page: Page, gap: float) -> list[Near]:
    """Return each text of *page* with less than *gap* of clear paper on one of its sides.

    A text can have two entries, one for the nearest text beside it and one for
    the nearest stroke. A letter that a symbol draws in its ink counts only as
    something beside another text.
    """
    style = page.placed.style
    named = kinds(page)
    drawn = list(items_of(draw(built, page).items))
    texts = [(t, fonts.ink(t, style)) for t in drawn if isinstance(t, Text)]
    strokes = [
        (s, scene.Box(*_reach(s))) for s in drawn if not isinstance(s, Text) and scene._path(s)
    ]
    out: list[Near] = []
    for i, (text, box) in enumerate(texts):
        if text.role == "mark":
            continue
        kind = named.get(text, f"figure {text.role}")
        beside = [(apart(box, b), t) for j, (t, b) in enumerate(texts) if j != i]
        if beside:
            least, other = min(beside, key=lambda each: each[0])
            if least < gap - EPS:
                out.append(Near(kind, named.get(other, other.role), text.text, other.text, least))
        close = [(s, b) for s, b in strokes if apart(box, b) < gap - EPS]
        if scene.struck([s for s, _ in close], grown(box, gap)):
            low, high = -min(box.w, box.h) / 2, gap
            for _ in range(20):
                half = (low + high) / 2
                if scene.struck([s for s, _ in close], grown(box, half)):
                    high = half
                else:
                    low = half
            role = next((s.role for s, _ in close if scene.struck([s], grown(box, high))), "line")
            out.append(Near(kind, "line", text.text, role, high))
    return out


def _reach(shape: Shape) -> tuple[float, float, float, float]:
    points = scene._path(shape)
    xs, ys = [x for x, _ in points], [y for _, y in points]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
