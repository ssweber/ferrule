"""Say which way the lines of a page run.

On a level page the lines of the circuits run to the right, and the tracks
stand one under the other. On an upright page the lines run down, and the
tracks stand side by side from left to right. The layout counts each place
twice: how far it is along the lines, and how far across them. A `Flow`
turns those two counts into x and y, and back. The code of the layout then
reads the same for both pages, and it never asks which page it is on.

```text
  LEVEL                    UPRIGHT

  along  ---->             along  |   across ---->
  across |                        v
         v
```

A text reads from left to right on both pages. So swapping x and y does not
give the place of a label, and `ferrule.labels` has the rules for that.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ferrule.scene import Box, Side

BandKind = Literal["columns", "tracks"]
"""The two kinds of bands that a grid cuts a page into: columns along the lines, and tracks across them."""

# A step out of each side of a cell, along the lines and across them.
_CELL: dict[str, tuple[float, float]] = {"N": (0, -1), "E": (1, 0), "S": (0, 1), "W": (-1, 0)}
# The side of the page that each step in x and y goes to.
_PAGE: dict[tuple[float, float], Side] = {
    (0, -1): "top",
    (1, 0): "right",
    (0, 1): "bottom",
    (-1, 0): "left",
}


@dataclass(frozen=True)
class Flow:
    """The way that the lines of a page run: `LEVEL` or `UPRIGHT`.

    `angle` is the angle of a line, clockwise from the +x direction. It is
    the one fact that the two values differ in, and every method reads it.
    """

    angle: Literal[0, 90]

    @property
    def side_by_side(self) -> BandKind:
        """The kind of band that stands side by side on the page.

        A line of text runs across these bands, so it gets its width from
        them. The placement sizes them first, because a text wraps to
        their width.
        """
        return "columns" if self.angle == 0 else "tracks"

    @property
    def stacked(self) -> BandKind:
        """The kind of band that stands one under the other. These bands get their height from the lines of text."""
        return "tracks" if self.angle == 0 else "columns"

    def face(self, side: str) -> Side:
        """Return the side of the page that side *side* of a cell faces. *side* is "N", "E", "S" or "W"."""
        return _PAGE[self.xy(*_CELL[side])]

    def xy(self, along: float, across: float) -> tuple[float, float]:
        """Return the x and the y of a place *along* the lines and *across* them."""
        return (along, across) if self.angle == 0 else (across, along)

    def along(self, x: float, y: float) -> float:
        """Return how far (*x*, *y*) is along the lines. For a width and a height, return the length along them."""
        return x if self.angle == 0 else y

    def across(self, x: float, y: float) -> float:
        """Return how far (*x*, *y*) is across the lines. For a width and a height, return the length across them."""
        return y if self.angle == 0 else x

    def spans(self, box: Box) -> tuple[float, float, float, float]:
        """Return where *box* starts and ends along the lines, and then where it starts and ends across them."""
        right, bottom = box.x + box.w, box.y + box.h
        if self.angle == 0:
            return box.x, right, box.y, bottom
        return box.y, bottom, box.x, right


LEVEL = Flow(angle=0)
UPRIGHT = Flow(angle=90)
