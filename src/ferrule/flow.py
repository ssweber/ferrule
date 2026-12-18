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

A text reads from left to right on both pages. So where a label stands
beside its line is no matter of x and y alone, and `ferrule.labels` has
those rules.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

from ferrule.scene import Box, Side

Bands = Literal["columns", "tracks"]
"""The two kinds of bands that a grid cuts a page into: columns along the lines, and tracks across them."""


@dataclass(frozen=True)
class Flow:
    """The way that the lines of a page run: `LEVEL` or `UPRIGHT`.

    `side_by_side` names the bands that stand side by side on the page. A
    line of text runs across them, so it gets its width from them.
    `stacked` names the bands that stand one under the other, which get
    their height from the lines of text. The placement sizes the bands
    that stand side by side first, because a text wraps to their width.

    `angle` is the angle of a line, clockwise from the +x direction.
    `faces` holds the side of the page that each side of a cell faces.
    """

    name: Literal["level", "upright"]
    side_by_side: Bands
    stacked: Bands
    angle: int
    faces: Mapping[str, Side] = field(compare=False, repr=False)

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


LEVEL = Flow(
    "level",
    side_by_side="columns",
    stacked="tracks",
    angle=0,
    faces=MappingProxyType({"N": "top", "E": "right", "S": "bottom", "W": "left"}),
)
UPRIGHT = Flow(
    "upright",
    side_by_side="tracks",
    stacked="columns",
    angle=90,
    faces=MappingProxyType({"N": "left", "E": "bottom", "S": "right", "W": "top"}),
)
