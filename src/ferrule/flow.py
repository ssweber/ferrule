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

Every text of a level page reads from left to right. On an upright page, a
text about a line reads up the line, and a text about a part stays level. A
style can turn the names of the pins too. So swapping x and y does not give
the place of a label, and `ferrule.labels` has the rules for that.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, TypeVar

from ferrule.scene import Box, Side

T = TypeVar("T")

Way = Literal[-1, 0, 1]
"""One step back, no step, or one step on, along an axis."""

WAY: Mapping[Side, tuple[Way, Way]] = MappingProxyType(
    {"top": (0, -1), "right": (1, 0), "bottom": (0, 1), "left": (-1, 0)}
)
"""How x and y change when you step out of a box through each side."""

_SIDES: dict[tuple[Way, Way], Side] = {step: side for side, step in WAY.items()}
# The side of a level page that each side of a cell faces.
_CELL: dict[str, Side] = {"N": "top", "E": "right", "S": "bottom", "W": "left"}


@dataclass(frozen=True)
class Flow:
    """The way that the lines of a page run: `LEVEL` or `UPRIGHT`.

    `_angle` is the angle of a line, clockwise from the +x direction. It is
    the one fact that the two values differ in. It is private, so that no
    other module can ask which way the lines run. The methods return
    places, boxes and angles on the page instead.
    """

    _angle: Literal[0, 90]

    def xy(self, along: T, across: T) -> tuple[T, T]:
        """Return the x and the y of a place *along* the lines and *across* them.

        It also says which of two things runs in x and which in y. The
        columns follow each other along the lines, and the tracks across
        them. So `xy(columns, tracks)` returns the bands that stand side by
        side, and then the bands that stand one under the other.
        """
        return (along, across) if self._angle == 0 else (across, along)

    def face(self, side: str) -> Side:
        """Return the side of the page that side *side* of a cell faces. *side* is "N", "E", "S" or "W"."""
        return _SIDES[self.xy(*WAY[_CELL[side]])]

    def turn(self, angle: float) -> float:
        """Return the angle on the page of *angle*, which counts clockwise from the way that the lines run."""
        return angle + self._angle

    def sweep(self, start: float, end: float) -> tuple[float, float]:
        """Return the angles on the page of an arc that runs from *start* to *end* on a level drawing.

        An angle counts clockwise from the +x direction. Swapping x and y
        mirrors an arc, so angle a becomes 90 - a and the ends change
        places.
        """
        if self._angle == 0:
            return start, end
        first = (90 - end) % 360
        return first, first + end - start

    def along(self, x: float, y: float) -> float:
        """Return how far (*x*, *y*) is along the lines. For a width and a height, return the length along them."""
        return x if self._angle == 0 else y

    def across(self, x: float, y: float) -> float:
        """Return how far (*x*, *y*) is across the lines. For a width and a height, return the length across them."""
        return y if self._angle == 0 else x

    def check_line_numbers(self) -> None:
        """Raise `ValueError` when a page that runs this way can have no line numbers.

        A line number counts down the page. On a level page, each track is
        on a line of its own, so the number names the track. The tracks of
        an upright page stand side by side, and each one runs through every
        line.
        """
        if self._angle != 0:
            raise ValueError(
                "a page with vertical circuits has no line numbers, and the border asks for them."
                ' Write `border = "zones"` or `circuits = "horizontal"`'
            )

    def spans(self, box: Box) -> tuple[float, float, float, float]:
        """Return where *box* starts and ends along the lines, and then where it starts and ends across them."""
        right, bottom = box.x + box.w, box.y + box.h
        if self._angle == 0:
            return box.x, right, box.y, bottom
        return box.y, bottom, box.x, right


LEVEL = Flow(_angle=0)
UPRIGHT = Flow(_angle=90)

# A foot rail puts the loads at one height on every page with vertical circuits. A page with
# horizontal circuits is wide, and the loads would stand far from their contacts.
FOOT: Mapping[Flow, int | None] = MappingProxyType({LEVEL: None, UPRIGHT: 19})
"""The `Style.foot` that goes with each flow, in grid units."""

FLOWS: Mapping[str, Flow] = MappingProxyType({"horizontal": LEVEL, "vertical": UPRIGHT})
"""Each flow by the name that a ferrule.toml writes, such as `circuits = "vertical"`.

Only `ferrule.settings` reads a name. The rest of the code takes the `Flow`,
so that no code can compare the name of one.
"""
